"""HTTP with a disk cache. A URL that is already cached is not requested again."""

import base64
import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from collections.abc import Callable

from backend.fetch.errors import FetchFailed
from backend.fetch.files import json_bytes, write_bytes

USER_AGENT = "OrbitalRosetta/0.1 (hackathon; SatNOGS CC BY-SA)"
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
        meta_path = self.folder / f"{self._key(url)}.meta.json"
        body_path = self.folder / f"{self._key(url)}.body"
        if not meta_path.is_file() or not body_path.is_file():
            return None
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta.get("url") != url:
            return None
        return Response(status=meta["status"], headers=meta["headers"], body=body_path.read_bytes(), url=url)

    def store(self, url: str, response: Response) -> None:
        # Request headers are not stored. The token never lands in the cache.
        kept = {name: response.headers[name] for name in response.headers if name.lower() in {"link", "content-type"}}
        key = self._key(url)
        write_bytes(self.folder / f"{key}.meta.json", json_bytes({"url": url, "status": response.status, "headers": kept}))
        write_bytes(self.folder / f"{key}.body", response.body)


def urllib_transport(url: str, headers: dict[str, str]) -> Response:
    request = urllib.request.Request(url, headers={**headers, "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            return Response(response.status, _header_map(response.headers), response.read(), response.geturl())
    except urllib.error.HTTPError as error:
        return Response(error.code, _header_map(error.headers), error.read(), url)
    except urllib.error.URLError as error:
        raise FetchFailed(f"request failed for {url}: {error.reason}") from error


def _header_map(headers: object) -> dict[str, str]:
    result = {}
    keys = getattr(headers, "keys", lambda: [])()
    for key in keys:
        if key is None:
            continue
        result[str(key)] = str(headers[key])
    return result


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
    delay = 2.0
    last_status = 0
    for attempt in range(attempts):
        response = transport(url, headers)
        if response.status == 429 and attempt + 1 < attempts:
            retry_after = response.headers.get("Retry-After", "")
            wait = float(retry_after) if retry_after.isdigit() else delay
            sleep(wait)
            delay = min(delay * 2, 60.0)
            last_status = 429
            continue
        last_status = response.status
        if response.status != 200:
            raise FetchFailed(f"HTTP {response.status} for {url}")
        cache.store(url, response)
        return response
    raise FetchFailed(f"HTTP {last_status} for {url}")


def read_json(response: Response) -> object:
    try:
        return json.loads(response.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise FetchFailed(f"response is not JSON for {response.url}") from error


def next_url(response: Response, body: object) -> str | None:
    """The next page, from a Link header or from a `next` string in the body."""
    link = ""
    for name, value in response.headers.items():
        if name.lower() == "link":
            link = value
            break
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
    if not isinstance(encoded, str):
        return None
    try:
        payload = urllib.parse.unquote(base64.b64decode(encoded).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not payload.startswith("p="):
        return None
    # The first '+' is the space in the timestamp. The zone's plus was percent-encoded.
    stamp = payload[2:].replace("+", " ", 1).replace(" ", "T", 1)
    if stamp.endswith("+00:00"):
        stamp = stamp[:-6] + "Z"
    if not stamp.endswith("Z"):
        return None
    try:
        moment = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ") - timedelta(seconds=1)
    except ValueError:
        return None
    kept = {key: values[0] for key, values in query.items() if key not in {"cursor", "end"} and values}
    kept["end"] = moment.strftime("%Y-%m-%dT%H:%M:%SZ")
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urllib.parse.urlencode(kept), ""))


def _oldest_timestamp(pages: list[object]) -> datetime | None:
    oldest: datetime | None = None
    for page in pages:
        items = page["results"] if isinstance(page, dict) and isinstance(page.get("results"), list) else page
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("timestamp"), str):
                continue
            text = item["timestamp"]
            if text.endswith("Z"):
                text = text[:-1]
            if "." in text:
                text = text.split(".", 1)[0]
            try:
                moment = datetime.strptime(text, "%Y-%m-%dT%H:%M:%S")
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
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urllib.parse.urlencode(kept), ""))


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
        if url in broken:
            url = _step_past(pages, start, seen)
            continue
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
                assert failure is not None
                raise failure
            url = jumped
            continue
        body = read_json(response)
        pages.append(body)
        nxt = next_url(response, body)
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
            if not any(code in str(error) for code in ("HTTP 500", "HTTP 502", "HTTP 503")):
                raise
            if attempt == 0:
                sleep(2)
    return None, failure
