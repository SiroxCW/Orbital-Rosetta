"""The `shortlist` and `fetch <norad>` commands."""

import json
import os
import re
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from collections.abc import Callable

from backend.fetch.client import Cache, Response, collect_pages, fetch_url, read_json
from backend.fetch.errors import FetchFailed
from backend.fetch.files import REPO_ROOT, data_dir, json_bytes, write_bytes
from backend.fetch.frames import combine_lines, items_of, lines_from_export, lines_from_pages, read_frame_lines
from backend.fetch.orbit import (
    _take,
    json_time,
    merge_records,
    newest_for_shortlist,
    record_norad,
    records_from_network,
    records_from_satchecker,
    satellite_name,
)

DB = "https://db.satnogs.org"
SATCHECKER = "https://satchecker.cps.iau.org/tools/get-tle-data/"
NETWORK = "https://network.satnogs.org/api/observations/"
CREDIT = "Satellite data: SatNOGS, CC BY-SA 4.0."
_JSON_UTC_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


def _validate_token(token: str) -> str:
    cleaned = token.strip()
    if cleaned == "":
        raise FetchFailed("config.json has no satnogs token")
    if not cleaned.isascii() or not all("!" <= ch <= "~" for ch in cleaned):
        raise FetchFailed("config.json has an invalid satnogs token")
    return cleaned


def load_token(path: Path) -> str:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise FetchFailed("config.json cannot be read") from error
    token = data.get("satnogs") if isinstance(data, dict) else None
    if not isinstance(token, str):
        raise FetchFailed("config.json has no satnogs token")
    return _validate_token(token)


def _db_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Token {_validate_token(token)}", "Accept": "application/json"}


def _public_headers() -> dict[str, str]:
    return {"Accept": "application/json"}


def telemetry_url(norad: int) -> str:
    return f"{DB}/api/telemetry/?satellite={norad}&format=json"


def satchecker_url(norad: int) -> str:
    query = urllib.parse.urlencode({"id": str(norad), "id_type": "catalog"})
    return f"{SATCHECKER}?{query}"


def network_url(norad: int, start: datetime, end: datetime) -> str:
    query = urllib.parse.urlencode(
        {
            "norad_cat_id": str(norad),
            "satellite__norad_cat_id": str(norad),
            "start": json_time(start),
            "end": json_time(end),
        }
    )
    return f"{NETWORK}?{query}"


def satellite_url(norad: int) -> str:
    return f"{DB}/api/satellites/?norad_cat_id={norad}&format=json"


def tle_list_url() -> str:
    return f"{DB}/api/tle/?format=json"


def _clock() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0, tzinfo=None)


def _name(
    norad: int,
    transport: Callable[[str, dict[str, str]], Response],
    cache: Cache,
    headers: dict[str, str],
    sleep: Callable[[float], None],
) -> str:
    response = fetch_url(transport, cache, satellite_url(norad), headers, sleep)
    return satellite_name(read_json(response), norad)


def _frame_lines(
    norad: int,
    folder: Path,
    transport: Callable[[str, dict[str, str]], Response],
    cache: Cache,
    headers: dict[str, str],
    sleep: Callable[[float], None],
) -> tuple[list[str], str, int]:
    frames_path = folder / "frames.csv"
    export_path = folder / "export.csv"
    meta_path = folder / "meta.json"
    existing_source = _existing_source(meta_path)
    # A website export is the fallback. It is used until an API download has been published.
    if export_path.is_file() and (not frames_path.is_file() or existing_source == "export"):
        exported = lines_from_export(export_path)
        existing_export = read_frame_lines(frames_path) if frames_path.is_file() else None
        return combine_lines(existing_export, exported), "export", 0
    skipped: list[str] = []
    pages = collect_pages(telemetry_url(norad), transport, cache, headers, sleep, skipped)
    fresh = lines_from_pages(pages)
    existing = read_frame_lines(frames_path) if frames_path.is_file() else None
    combined = combine_lines(existing, fresh)
    if not combined:
        raise FetchFailed(f"SatNOGS DB returned no messages for {norad}")
    return combined, "api", len(skipped)


def _existing_source(meta_path: Path) -> str | None:
    meta = _read_json_dict(meta_path)
    source = meta.get("source") if meta is not None else None
    return source if source in {"api", "export"} else None


def _message_time_bounds(lines: list[str]) -> tuple[datetime, datetime]:
    first_text = min(line[:19] for line in lines)
    last_text = max(line[:19] for line in lines)
    return datetime.fromisoformat(first_text), datetime.fromisoformat(last_text)


def _network_records(
    norad: int,
    start: datetime,
    end: datetime,
    transport: Callable[[str, dict[str, str]], Response],
    cache: Cache,
    sleep: Callable[[float], None],
) -> tuple[list[dict[str, str]], list[str]]:
    pages = collect_pages(network_url(norad, start, end), transport, cache, _public_headers(), sleep)
    records: list[dict[str, str]] = []
    skipped: list[str] = []
    for page in pages:
        found, notes = records_from_network(page, norad)
        records.extend(found)
        skipped.extend(notes)
    return records, skipped


def _history(
    norad: int,
    lines: list[str],
    transport: Callable[[str, dict[str, str]], Response],
    cache: Cache,
    sleep: Callable[[float], None],
) -> tuple[list[dict[str, str]], list[str]]:
    satchecker = fetch_url(transport, cache, satchecker_url(norad), _public_headers(), sleep)
    checker_records, skipped = records_from_satchecker(read_json(satchecker))
    network_records: list[dict[str, str]] = []
    if lines:
        first_message, last_message = _message_time_bounds(lines)
        if checker_records:
            first_epoch = datetime.strptime(min(record["epoch_utc"] for record in checker_records), "%Y-%m-%dT%H:%M:%SZ")
            # Only the period SatChecker does not cover. For 61784 that is November 2024.
            if first_message < first_epoch:
                found, notes = _network_records(norad, first_message, first_epoch, transport, cache, sleep)
                network_records.extend(found)
                skipped.extend(notes)
        else:
            found, notes = _network_records(norad, first_message, last_message, transport, cache, sleep)
            network_records.extend(found)
            skipped.extend(notes)
    merged = merge_records([checker_records, network_records])
    if not merged:
        raise FetchFailed(f"no usable orbit record for {norad}")
    return merged, skipped


def _meta(norad: int, name: str, lines: list[str], source: str, fetched_at: datetime) -> dict:
    if lines:
        first_dt, last_dt = _message_time_bounds(lines)
        first_utc = json_time(first_dt)
        last_utc = json_time(last_dt)
    else:
        first_utc = None
        last_utc = None
    return {
        "norad": norad,
        "name": name,
        "message_count": len(lines),
        "first_message_utc": first_utc,
        "last_message_utc": last_utc,
        "fetched_at_utc": json_time(fetched_at),
        "source": source,
    }


def _read_json_dict(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _publish(folder: Path, lines: list[str], history: list[dict], meta: dict) -> None:
    frames_path = folder / "frames.csv"
    history_path = folder / "tle_history.json"
    meta_path = folder / "meta.json"
    frames_bytes = "".join(lines).encode("utf-8")
    history_bytes = json_bytes(history)
    same_frames = frames_path.is_file() and frames_path.read_bytes() == frames_bytes
    same_history = history_path.is_file() and history_path.read_bytes() == history_bytes
    if same_frames and same_history:
        current = _read_json_dict(meta_path)
        prev_fetched = current.get("fetched_at_utc") if current is not None else None
        if current is not None and isinstance(prev_fetched, str) and _JSON_UTC_RE.fullmatch(prev_fetched):
            kept = dict(current)
            kept["fetched_at_utc"] = meta["fetched_at_utc"]
            if kept == meta:
                return
    # Write only files that changed, keeping meta.json last.
    if not same_frames:
        write_bytes(frames_path, frames_bytes)
    if not same_history:
        write_bytes(history_path, history_bytes)
    write_bytes(meta_path, json_bytes(meta))


def run_fetch(
    norad: int,
    *,
    token: str,
    transport: Callable[[str, dict[str, str]], Response],
    sleep: Callable[[float], None],
    now: datetime | None = None,
    folder_root: Path | None = None,
) -> str:
    if norad < 1:
        raise FetchFailed("the satellite number must be a positive integer")
    moment = now or _clock()
    base = folder_root if folder_root is not None else data_dir()
    folder = base / str(norad)
    cache = Cache(folder / "cache")
    headers = _db_headers(token)
    name = _name(norad, transport, cache, headers, sleep)
    lines, source, skipped_pages = _frame_lines(norad, folder, transport, cache, headers, sleep)
    history, skipped = _history(norad, lines, transport, cache, sleep)
    _publish(folder, lines, history, _meta(norad, name, lines, source, moment))
    note = f" Skipped {len(skipped)} unreadable orbit records." if skipped else ""
    if skipped_pages:
        note += f" Skipped {skipped_pages} telemetry pages the API refused."
    return f"{norad}: {len(lines)} messages, {len(history)} orbit records.{note} {CREDIT}"


def run_shortlist(
    *,
    token: str,
    transport: Callable[[str, dict[str, str]], Response],
    sleep: Callable[[float], None],
    now: datetime | None = None,
    root: Path | None = None,
    folder_root: Path | None = None,
) -> str:
    moment = now or _clock()
    repo = root if root is not None else REPO_ROOT
    base = folder_root if folder_root is not None else data_dir()
    override_satellites = os.environ.get("ROSETTA_SATELLITES_FILE") if root is None else None
    satellites_path = Path(override_satellites) if override_satellites else repo / "satellites.json"
    try:
        numbers = json.loads(satellites_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise FetchFailed("satellites.json cannot be read") from error
    if (
        not isinstance(numbers, list)
        or not numbers
        or not all(isinstance(number, int) and not isinstance(number, bool) and number > 0 for number in numbers)
        or len(set(numbers)) != len(numbers)
    ):
        raise FetchFailed("satellites.json is not a list of satellite numbers")
    headers = _db_headers(token)
    shared = Cache(base / "cache")
    pages = collect_pages(tle_list_url(), transport, shared, headers, sleep)
    listing: list[object] = []
    for page in pages:
        listing.extend(items_of(page, "the SatNOGS DB orbit list"))
    if listing and not any(isinstance(item, dict) and ("tle1" in item or "norad_cat_id" in item) for item in listing):
        raise FetchFailed("SatNOGS DB orbit list has neither tle1 nor norad_cat_id")
    wanted = set(numbers)
    by_norad: dict[int, list[dict]] = {}
    for item in listing:
        if not isinstance(item, dict):
            continue
        key = record_norad(item)
        if key in wanted:
            by_norad.setdefault(key, []).append(item)
    satellites = []
    for norad in numbers:
        cache = Cache(base / str(norad) / "cache")
        name = _name(norad, transport, cache, headers, sleep)
        records, _skipped = _take(by_norad.get(norad, []), "tle1", "tle2", "satnogs_db")
        satellites.append({"norad": norad, "name": name, "tle": newest_for_shortlist(records)})
    payload = {"fetched_at_utc": json_time(moment), "satellites": satellites}
    path = base / "shortlist.json"
    new_bytes = json_bytes(payload)
    current = _read_json_dict(path)
    prev_fetched = current.get("fetched_at_utc") if current is not None else None
    if (
        current is not None
        and isinstance(prev_fetched, str)
        and _JSON_UTC_RE.fullmatch(prev_fetched)
        and {**payload, "fetched_at_utc": prev_fetched} == current
    ):
        return f"shortlist: {len(satellites)} satellites, unchanged. {CREDIT}"
    write_bytes(path, new_bytes)
    return f"shortlist: {len(satellites)} satellites. {CREDIT}"
