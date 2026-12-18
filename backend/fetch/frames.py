"""Turn telemetry answers and a website export into frames.csv rows."""

from collections import Counter
from datetime import datetime
from pathlib import Path

from backend.fetch.errors import FetchFailed

_CSV_TIME = "%Y-%m-%d %H:%M:%S"
_HEX = set("0123456789abcdefABCDEF")


def csv_time(moment: datetime) -> str:
    return moment.strftime(_CSV_TIME)


def parse_api_time(value: object) -> datetime:
    """UTC timestamp as the telemetry API sends it, truncated to the second."""
    if not isinstance(value, str):
        raise FetchFailed("a message has no timestamp")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1]
    elif text.endswith("+00:00"):
        text = text[:-6]
    else:
        raise FetchFailed(f"a message timestamp is not UTC: {value}")
    if "." in text:
        text = text.split(".", 1)[0]
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%S")
    except ValueError as error:
        raise FetchFailed(f"a message timestamp is not a real time: {value}") from error


def observation_text(value: object) -> str:
    """The observation id. The telemetry schema names this field `observation_id`."""
    if value is None or value == "":
        return ""
    if isinstance(value, bool) or isinstance(value, float):
        raise FetchFailed("a message observation_id is not digits")
    if isinstance(value, int):
        if value < 0:
            raise FetchFailed("a message observation_id is not digits")
        return str(value)
    if isinstance(value, str) and value.isdigit():
        return value
    raise FetchFailed("a message observation_id is not digits")


def frame_line(moment: datetime, frame: object, observation: object, observer: object) -> str:
    if not isinstance(frame, str) or not frame or len(frame) % 2 != 0 or any(char not in _HEX for char in frame):
        raise FetchFailed("a message frame is not hex with an even number of digits")
    if not isinstance(observer, str):
        raise FetchFailed("a message has no observer")
    if "|" in frame or "|" in observer or "\n" in observer or "\r" in observer:
        raise FetchFailed("a message frame or observer contains '|' or a line break")
    return f"{csv_time(moment)}|{frame}|{observation_text(observation)}|{observer}\n"


def line_from_telemetry(item: object) -> str:
    if not isinstance(item, dict):
        raise FetchFailed("a telemetry entry is not an object")
    missing = [key for key in ("timestamp", "frame", "observer") if key not in item]
    if missing:
        raise FetchFailed(f"a telemetry entry has no {', '.join(missing)}")
    return frame_line(
        parse_api_time(item["timestamp"]),
        item["frame"],
        item.get("observation_id"),
        item["observer"],
    )


def items_of(body: object, what: str) -> list:
    """A page that is either a list or an object with a `results` list."""
    if isinstance(body, list):
        return body
    if isinstance(body, dict) and isinstance(body.get("results"), list):
        return body["results"]
    raise FetchFailed(f"{what} is neither a list nor an object with results")


def lines_from_pages(pages: list[object]) -> list[str]:
    lines = []
    for page in pages:
        for item in items_of(page, "a telemetry page"):
            lines.append(line_from_telemetry(item))
    return lines


def sort_lines(lines: list[str]) -> list[str]:
    """Oldest receive time first. Equal times keep the order they arrived in."""
    return [line for _, line in sorted(enumerate(lines), key=lambda pair: (pair[1].split("|", 1)[0], pair[0]))]


def combine_lines(existing: list[str] | None, fresh: list[str]) -> list[str]:
    """First write sorts. Later writes append only rows that are not stored yet."""
    if existing is None:
        return sort_lines(fresh)
    # Counts, not a set: a repeated identical message stays repeated.
    left = Counter(existing)
    extra = []
    for line in fresh:
        if left[line]:
            left[line] -= 1
        else:
            extra.append(line)
    return existing + extra


def read_frame_lines(path: Path) -> list[str]:
    text = path.read_bytes().decode("utf-8")
    if "\r" in text:
        raise FetchFailed(f"{path.name} has Windows line ends")
    parts = text.split("\n")
    if parts and parts[-1] == "":
        parts.pop()
    return [f"{part}\n" for part in parts]


def lines_from_export(path: Path) -> list[str]:
    """A SatNOGS website export already has the four parts. The first write sorts it."""
    text = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n").decode("utf-8")
    lines = []
    for raw in text.split("\n"):
        if raw == "":
            continue
        parts = raw.split("|")
        if len(parts) != 4:
            raise FetchFailed("export.csv has a row that does not have four parts")
        try:
            moment = datetime.strptime(parts[0], _CSV_TIME)
        except ValueError as error:
            raise FetchFailed("export.csv has a row whose time is not YYYY-MM-DD HH:MM:SS") from error
        lines.append(frame_line(moment, parts[1], parts[2], parts[3]))
    if not lines:
        raise FetchFailed("export.csv has no messages")
    return sort_lines(lines)
