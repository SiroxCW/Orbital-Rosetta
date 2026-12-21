"""Orbit records from SatChecker, SatNOGS Network and SatNOGS DB."""

import calendar
import math
from datetime import datetime, timedelta

from backend.fetch.errors import FetchFailed
from backend.fetch.frames import items_of

_JSON_TIME = "%Y-%m-%dT%H:%M:%SZ"


def json_time(moment: datetime) -> str:
    return moment.strftime(_JSON_TIME)


def epoch_from_line1(line1: str) -> datetime | None:
    """The epoch stored in columns 19-32 of line 1, rounded to the nearest second."""
    if len(line1) != 69 or not line1.startswith("1 "):
        return None
    year_text = line1[18:20]
    if not (year_text.isascii() and year_text.isdigit()):
        return None
    two_digit_year = int(year_text)
    try:
        day_of_year = float(line1[20:32])
    except ValueError:
        return None
    # Two digits. 57 to 99 mean 1957 to 1999, the years this format has been in use.
    year = 2000 + two_digit_year if two_digit_year < 57 else 1900 + two_digit_year
    max_day = 367.0 if calendar.isleap(year) else 366.0
    if not math.isfinite(day_of_year) or not (1.0 <= day_of_year < max_day):
        return None
    try:
        raw = datetime(year, 1, 1) + timedelta(days=day_of_year - 1)
    except (ValueError, OverflowError):
        return None
    if raw.microsecond >= 500_000:
        raw += timedelta(seconds=1)
    return raw.replace(microsecond=0)


def record_from_lines(line1: object, line2: object, source: str) -> tuple[dict[str, str] | None, str | None]:
    """One orbit record, or a reason it was skipped."""
    if not isinstance(line1, str) or not isinstance(line2, str):
        return None, "orbit lines are missing"
    if (
        len(line1) != 69
        or len(line2) != 69
        or not line1.startswith("1 ")
        or not line2.startswith("2 ")
        or not all(" " <= ch <= "~" for ch in line1)
        or not all(" " <= ch <= "~" for ch in line2)
    ):
        return None, "orbit lines are not 69 characters"
    epoch = epoch_from_line1(line1)
    if epoch is None:
        return None, "orbit line 1 has no epoch"
    return (
        {
            "epoch_utc": json_time(epoch),
            "line1": line1,
            "line2": line2,
            "source": source,
        },
        None,
    )


def _take(items: list, line1_key: str, line2_key: str, source: str) -> tuple[list[dict[str, str]], list[str]]:
    records = []
    skipped = []
    for item in items:
        if not isinstance(item, dict):
            raise FetchFailed(f"a {source} entry is not an object")
        record, reason = record_from_lines(item.get(line1_key), item.get(line2_key), source)
        if record is None:
            # An observation may simply have no orbit record stored. A present but
            # unreadable pair is named. A missing pair is not an error.
            if item.get(line1_key) is not None or item.get(line2_key) is not None:
                skipped.append(f"{source}: {reason}")
            continue
        records.append(record)
    return records, skipped


def records_from_satchecker(body: object) -> tuple[list[dict[str, str]], list[str]]:
    if not isinstance(body, dict) or not isinstance(body.get("data"), list):
        raise FetchFailed("SatChecker answer has no data list")
    return _take(body["data"], "tle_line1", "tle_line2", "satchecker")


def records_from_network(body: object, norad: int) -> tuple[list[dict[str, str]], list[str]]:
    items = items_of(body, "a SatNOGS Network page")
    for item in items:
        if not isinstance(item, dict):
            raise FetchFailed("a SatNOGS Network observation is not an object")
        listed = item.get("norad_cat_id")
        if listed is not None and listed != norad:
            raise FetchFailed("SatNOGS Network returned another satellite; the filter was ignored")
    return _take(items, "tle1", "tle2", "satnogs_network")


def record_norad(item: dict) -> int | None:
    """Prefer the object's norad_cat_id. Otherwise use the catalog number in line 1."""
    listed = item.get("norad_cat_id")
    if isinstance(listed, int) and not isinstance(listed, bool):
        return listed
    line1 = item.get("tle1")
    if isinstance(line1, str) and len(line1) >= 7:
        cat = line1[2:7].lstrip(" ")
        if cat and cat.isascii() and cat.isdigit():
            return int(cat)
    return None


def _belongs(item: dict, norad: int) -> bool:
    return record_norad(item) == norad


def records_from_db(body: object, norad: int) -> tuple[list[dict[str, str]], list[str]]:
    matched = []
    for item in items_of(body, "the SatNOGS DB orbit list"):
        if isinstance(item, dict) and _belongs(item, norad):
            matched.append(item)
    return _take(matched, "tle1", "tle2", "satnogs_db")


def newest_for_shortlist(records: list[dict[str, str]]) -> dict[str, str] | None:
    """The shortlist object has no source key."""
    if not records:
        return None
    chosen = max(records, key=lambda record: record["epoch_utc"])
    return {"epoch_utc": chosen["epoch_utc"], "line1": chosen["line1"], "line2": chosen["line2"]}


def merge_records(groups: list[list[dict[str, str]]]) -> list[dict[str, str]]:
    """Earlier groups win when two records share an epoch. The result is oldest first."""
    kept: dict[str, dict[str, str]] = {}
    for group in groups:
        for record in group:
            kept.setdefault(record["epoch_utc"], record)
    return [kept[epoch] for epoch in sorted(kept)]


def satellite_name(body: object, norad: int) -> str:
    # A filter for one satellite is sometimes a single object, sometimes a list.
    if isinstance(body, dict) and "results" not in body:
        body = [body]
    for item in items_of(body, "the SatNOGS DB satellite answer"):
        if isinstance(item, dict) and item.get("norad_cat_id") == norad:
            name = item.get("name")
            if not isinstance(name, str) or name == "":
                raise FetchFailed(f"SatNOGS DB satellite {norad} has no name")
            return name
    raise FetchFailed(f"SatNOGS DB has no satellite {norad}")
