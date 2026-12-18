"""HTTP with a disk cache. A URL that is already cached is not requested again."""

import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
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


def collect_pages(
    start: str,
    transport: Callable[[str, dict[str, str]], Response],
    cache: Cache,
    headers: dict[str, str],
    sleep: Callable[[float], None],
) -> list[object]:
    pages = []
    url: str | None = start
    seen: set[str] = set()
    while url is not None:
        if url in seen:
            raise FetchFailed(f"pagination repeated {url}")
        seen.add(url)
        response = fetch_url(transport, cache, url, headers, sleep)
        body = read_json(response)
        pages.append(body)
        url = next_url(response, body)
    return pages
