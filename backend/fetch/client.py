"""HTTP with a disk cache. A URL that is already cached is not requested again."""

import base64
import gzip
import hashlib
import http.client
import json
import math
import re
import urllib.error
import urllib.parse
import urllib.request
import zlib
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from collections.abc import Callable

from backend.fetch.errors import FetchFailed
from backend.fetch.files import json_bytes, write_bytes

USER_AGENT = "OrbitalRosetta/0.1 (hackathon; SatNOGS CC BY-SA)"
REQUEST_TIMEOUT_S = 90
INITIAL_BACKOFF_S = 2.0
MAX_BACKOFF_S = 60.0
MAX_RETRY_AFTER_S = 120.0
SERVER_ERROR_RETRY_DELAY_S = 2.0
_RETRYABLE_SERVER_STATUSES = {500, 502, 503, 504}
_NEXT = re.compile(r"<([^>]+)>\s*;\s*rel=\"?next\"?")


@dataclass
class Response:
    status: int
    headers: dict[str, str]
    body: bytes
    url: str


class Cache:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def _key(self, url: str) -> str:
        return hashlib.sha256(url.encode("utf-8")).hexdigest()

    def load(self, url: str) -> Response | None:
        key = self._key(url)
        meta_path = self.folder / f"{key}.meta.json"
        body_path = self.folder / f"{key}.body"
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if not isinstance(meta, dict) or meta.get("url") != url:
                return None
            status = meta["status"]
            headers = meta["headers"]
            if type(status) is not int or status != 200:
                return None
            if not isinstance(headers, dict) or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in headers.items()
            ):
                return None
            return Response(status=status, headers=headers, body=body_path.read_bytes(), url=url)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError):
            return None

    def store(self, url: str, response: Response) -> None:
        # Request headers are not stored. The token never lands in the cache.
        kept = {name: response.headers[name] for name in response.headers if name.lower() in {"link", "content-type"}}
        key = self._key(url)
        # Write body before meta so an interrupted update never exposes new meta over an old body.
        write_bytes(self.folder / f"{key}.body", response.body)
        write_bytes(self.folder / f"{key}.meta.json", json_bytes({"url": url, "status": response.status, "headers": kept}))


def _header(headers: dict[str, str], name: str) -> str:
    target = name.lower()
    for key, value in headers.items():
        if key.lower() == target:
            return value
    return ""


def _decode_body(body: bytes, headers: dict[str, str], *, url: str, allow_corrupt: bool = False) -> bytes:
    encoding = _header(headers, "content-encoding").lower()
    if "gzip" in encoding and body.startswith(b"\x1f\x8b"):
        try:
            return gzip.decompress(body)
        except (OSError, EOFError, zlib.error) as error:
            if allow_corrupt:
                return b""
            raise FetchFailed(f"corrupt gzip response for {url}") from error
    return body


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is None:
            return None
        old_origin = urllib.parse.urlsplit(req.full_url)[:2]
        new_origin = urllib.parse.urlsplit(redirected.full_url)[:2]
        if old_origin != new_origin:
            # Never forward credentials across scheme downgrades (https -> http) or hosts.
            redirected.headers.pop("Authorization", None)
            redirected.unredirected_hdrs.pop("Authorization", None)
        return redirected


_OPENER = urllib.request.build_opener(_SafeRedirectHandler)


def urllib_transport(url: str, headers: dict[str, str]) -> Response:
    request_headers = {**headers, "User-Agent": USER_AGENT}
    if not _header(request_headers, "accept-encoding"):
        request_headers["Accept-Encoding"] = "gzip"
    request = urllib.request.Request(url, headers=request_headers)
    try:
        with _OPENER.open(request, timeout=REQUEST_TIMEOUT_S) as response:
            resp_headers = _header_map(response.headers)
            body = _decode_body(response.read(), resp_headers, url=url)
            return Response(response.status, resp_headers, body, response.geturl())
    except urllib.error.HTTPError as error:
        with error:
            resp_headers = _header_map(error.headers)
            body = _decode_body(error.read(), resp_headers, url=url, allow_corrupt=True)
        return Response(error.code, resp_headers, body, url)
    except (urllib.error.URLError, TimeoutError, http.client.HTTPException, OSError, ValueError) as error:
        reason = getattr(error, "reason", error)
        raise FetchFailed(f"request failed for {url}: {reason}") from error


def _header_map(headers: object) -> dict[str, str]:
    result = {}
    keys = getattr(headers, "keys", lambda: [])()
    for key in keys:
        if key is None:
            continue
        result[str(key)] = str(headers[key])
    return result


def _parse_retry_after(headers: dict[str, str], default: float, url: str) -> float:
    raw = _header(headers, "retry-after").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    if not math.isfinite(value) or value < 0:
        return default
    if value > MAX_RETRY_AFTER_S:
        raise FetchFailed(f"HTTP 429 for {url} (Retry-After {raw}s exceeds limit)", status=429)
    return value


def fetch_url(
    transport: Callable[[str, dict[str, str]], Response],
    cache: Cache,
    url: str,
    headers: dict[str, str],
    sleep: Callable[[float], None],
    attempts: int = 5,
) -> Response:
    cached = cache.load(url)
    if cached is not None:
        return cached
    delay = INITIAL_BACKOFF_S
    last_status = 0
    for attempt in range(attempts):
        response = transport(url, headers)
        if response.status == 429 and attempt + 1 < attempts:
            sleep(_parse_retry_after(response.headers, delay, url))
            delay = min(delay * 2, MAX_BACKOFF_S)
            last_status = 429
            continue
        last_status = response.status
        if response.status != 200:
            raise FetchFailed(f"HTTP {response.status} for {url}", status=response.status)
        cache.store(url, response)
        return response
    raise FetchFailed(f"HTTP {last_status} for {url}", status=last_status)


def read_json(response: Response) -> object:
    try:
        return json.loads(response.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise FetchFailed(f"response is not JSON for {response.url}") from error


def next_url(response: Response, body: object) -> str | None:
    """The next page, from a Link header or from a `next` string in the body."""
    link = _header(response.headers, "link")
    match = _NEXT.search(link)
    if match:
        return urllib.parse.urljoin(response.url, match.group(1))
    if isinstance(body, dict) and isinstance(body.get("next"), str) and body["next"]:
        return urllib.parse.urljoin(response.url, body["next"])
    return None


def url_before_failing_cursor(url: str) -> str | None:
    """The next telemetry request when a cursor page returns HTTP 500.

    SatNOGS sometimes crashes on one cursor. That cursor carries the time of
    the page it cannot serve. Asking for everything one second earlier steps
    past it. Returns None when the URL is not one of those telemetry cursors.
    """
    parsed = urllib.parse.urlsplit(url)
    if "/api/telemetry/" not in parsed.path:
        return None
    query = urllib.parse.parse_qs(parsed.query)
    encoded = query.get("cursor", [None])[0]
    if not isinstance(encoded, str) or not encoded:
        return None
    unquoted = urllib.parse.unquote(encoded)
    padded = unquoted + "=" * (-len(unquoted) % 4)
    try:
        raw = base64.urlsafe_b64decode(padded).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return None
    cursor_params = urllib.parse.parse_qs(raw)
    position = cursor_params.get("p", [None])[0]
    if not isinstance(position, str):
        return None
    stamp = position.strip().replace(" ", "T", 1)
    if stamp.endswith("Z"):
        stamp = stamp[:-1]
    elif stamp.endswith("+00:00"):
        stamp = stamp[:-6]
    else:
        return None
    if "." in stamp:
        stamp, frac = stamp.split(".", 1)
        if not frac or not (frac.isascii() and frac.isdigit()):
            return None
    if len(stamp) != 19 or stamp[10] != "T":
        return None
    try:
        moment = datetime.fromisoformat(stamp)
    except ValueError:
        return None
    return _page_ending_before(url, moment)


def _oldest_timestamp(pages: list[object]) -> datetime | None:
    oldest: datetime | None = None
    for page in pages:
        items = page["results"] if isinstance(page, dict) and isinstance(page.get("results"), list) else page
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("timestamp"), str):
                continue
            text = item["timestamp"].strip()
            if text.endswith("Z"):
                text = text[:-1]
            elif text.endswith("+00:00"):
                text = text[:-6]
            else:
                continue
            if "." in text:
                text = text.split(".", 1)[0]
            if len(text) != 19 or text[10] != "T":
                continue
            try:
                moment = datetime.fromisoformat(text)
            except ValueError:
                continue
            if oldest is None or moment < oldest:
                oldest = moment
    return oldest


def _page_ending_before(start: str, moment: datetime) -> str:
    """Same query as `start`, without a cursor, ending one second before `moment`."""
    parsed = urllib.parse.urlsplit(start)
    query = urllib.parse.parse_qs(parsed.query)
    kept = {key: values[0] for key, values in query.items() if key not in {"cursor", "end"} and values}
    kept["end"] = (moment - timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return urllib.parse.urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path, urllib.parse.urlencode(sorted(kept.items())), "")
    )


def collect_pages(
    start: str,
    transport: Callable[[str, dict[str, str]], Response],
    cache: Cache,
    headers: dict[str, str],
    sleep: Callable[[float], None],
    skipped: list[str] | None = None,
) -> list[object]:
    pages: list[object] = []
    url: str | None = start
    seen: set[str] = set()
    broken: set[str] = set()
    while url is not None:
        if url in seen:
            raise FetchFailed(f"pagination repeated {url}")
        seen.add(url)
        response, failure = _load_page(transport, cache, url, headers, sleep)
        if response is None:
            broken.add(url)
            if skipped is not None:
                skipped.append(url)
            jumped = url_before_failing_cursor(url)
            if jumped is None or jumped in seen:
                raise failure or FetchFailed(f"failed to load {url}")
            url = jumped
            continue
        body = read_json(response)
        pages.append(body)
        nxt = next_url(response, body)
        if nxt is not None and _header(headers, "authorization"):
            if urllib.parse.urlsplit(nxt)[:2] != urllib.parse.urlsplit(start)[:2]:
                raise FetchFailed(f"refusing to send credentials to {nxt}")
        url = _step_past(pages, start, seen) if nxt in broken else nxt
    return pages


def _step_past(pages: list[object], start: str, seen: set[str]) -> str:
    oldest = _oldest_timestamp(pages)
    if oldest is None:
        raise FetchFailed("pagination could not step past a page the API refused")
    jumped = _page_ending_before(start, oldest)
    if jumped in seen:
        raise FetchFailed("pagination could not step past a page the API refused")
    return jumped


def _load_page(
    transport: Callable[[str, dict[str, str]], Response],
    cache: Cache,
    url: str,
    headers: dict[str, str],
    sleep: Callable[[float], None],
) -> tuple[Response | None, FetchFailed | None]:
    """One retry for a server error. Other failures are raised at once."""
    failure: FetchFailed | None = None
    for attempt in range(2):
        try:
            return fetch_url(transport, cache, url, headers, sleep), None
        except FetchFailed as error:
            failure = error
            if error.status not in _RETRYABLE_SERVER_STATUSES:
                raise
            if attempt == 0:
                sleep(SERVER_ERROR_RETRY_DELAY_S)
    return None, failure
