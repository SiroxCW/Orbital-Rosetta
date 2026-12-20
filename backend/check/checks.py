"""The contract checks of contracts/README.md, section 6.

Every check returns a list of problems in plain words. An empty list means
that the file keeps the contract.
"""

import csv
import functools
import io
import json
import math
import re
import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_DIR = REPO_ROOT / "contracts" / "schemas"

ORBIT_COLUMNS = [
    "row",
    "export_utc",
    "observer",
    "frame_utc",
    "rx_illum",
    "rx_lat",
    "rx_lon",
    "rx_alt_km",
    "mag_expected_nt",
    "station_elev_deg",
    "tle_age_days",
    "time_quality",
]
DECODED_COLUMNS = [
    "frame_row",
    "frame_utc",
    "observer",
    "time_quality",
    "duplicate",
    "frame_len",
    "frame_type",
    "record_type",
    "record_index",
    "record_utc",
    "rx_illum",
    "rx_lat",
    "rx_lon",
    "rx_alt_km",
]
ILLUMINATIONS = {"sunlit", "penumbra", "eclipse"}
PLAIN_QUALITIES = {"ok", "bad", "unchecked"}
FORBIDDEN_NULL_CELLS = {"NaN", "nan", "null", "None", "-"}
DECODED_NUMBER_LIMITS: dict[str, tuple[float | None, float | None]] = {
    "rx_lat": (-90, 90),
    "rx_lon": (-180, 180),
    "rx_alt_km": (None, None),
}
STEP_NAMES = {
    1: "Load data",
    2: "Check feasibility",
    3: "Sort messages",
    4: "Match against physics",
    5: "Write outputs",
    6: "Test decoder",
}
# (lowest, highest) allowed value. None means no limit.
ORBIT_NUMBER_LIMITS: dict[str, tuple[float | None, float | None]] = {
    "rx_lat": (-90, 90),
    "rx_lon": (-180, 180),
    "rx_alt_km": (None, None),
    "mag_expected_nt": (None, None),
    "tle_age_days": (0, None),
}
MAX_RECORD_AFTER_FRAME = timedelta(minutes=10)

CSV_TIME = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")
JSON_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
HEX = re.compile(r"([0-9A-Fa-f]{2})*")
DIGITS = re.compile(r"\d*")
NUMBER = re.compile(r"[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?")
FIXED_QUALITY = re.compile(r"fixed_([+-]\d+)h")
FRAME_TYPE = re.compile(r"[A-Za-z0-9_]+")


@dataclass(frozen=True)
class Frame:
    """What the other files repeat from one row of frames.csv."""

    time_text: str
    time: datetime
    observer: str


@dataclass(frozen=True)
class FileResult:
    """The outcome for one contract file. `problems` is None when the file is not there."""

    path: Path
    problems: list[str] | None

    @property
    def failed(self) -> bool:
        return bool(self.problems)


# --- reading -----------------------------------------------------------------


def csv_time(text: str) -> datetime | None:
    if not CSV_TIME.fullmatch(text):
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def json_time(text: str) -> datetime | None:
    if not JSON_TIME.fullmatch(text):
        return None
    try:
        return datetime.fromisoformat(text[:-1])
    except ValueError:
        return None


def number(text: str) -> float | None:
    """The value of a CSV cell, or None when it is not a finite number."""
    if not NUMBER.fullmatch(text):
        return None
    value = float(text)
    return value if math.isfinite(value) else None


def whole_number(text: str) -> int | None:
    """Accepts `7` and `7.0`, as the contract asks of every reader."""
    value = number(text)
    if value is None or not value.is_integer():
        return None
    return int(value)


def read_text(path: Path) -> tuple[str, list[str]]:
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        return "", [f"is not UTF-8: {error}"]
    if "\r" in text:
        return "", ["has line ends other than \\n"]
    return text, []


def read_json(path: Path) -> tuple[Any, list[str]]:
    text, problems = read_text(path)
    if problems:
        return None, problems
    try:
        return json.loads(text), []
    except json.JSONDecodeError as error:
        return None, [f"is not valid JSON: {error}"]


@functools.cache
def validator(schema_name: str) -> Draft202012Validator:
    # The API validates several answers per second, so each schema is read once.
    schema = json.loads((SCHEMA_DIR / schema_name).read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


def schema_problems(value: Any, schema_name: str) -> list[str]:
    errors = sorted(validator(schema_name).iter_errors(value), key=lambda e: list(e.absolute_path))
    return [f"{error.json_path}: {error.message}" for error in errors]


_JSON_CACHE_MAX = 128
_json_cache: OrderedDict[tuple[Path, str], tuple[tuple[int, int, int], Any, list[str]]] = OrderedDict()
_json_cache_lock = threading.Lock()


def read_checked_json(path: Path, schema_name: str) -> tuple[Any, list[str]]:
    try:
        stat = path.stat()
    except OSError:
        value, problems = read_json(path)
        if problems:
            return None, problems
        return value, schema_problems(value, schema_name)
    stamp = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
    key = (path, schema_name)
    with _json_cache_lock:
        hit = _json_cache.get(key)
        if hit is not None and hit[0] == stamp:
            _json_cache.move_to_end(key)
            return hit[1], list(hit[2])
    value, problems = read_json(path)
    checked_problems = problems if problems else schema_problems(value, schema_name)
    stored_value = None if problems else value
    with _json_cache_lock:
        _json_cache[key] = (stamp, stored_value, checked_problems)
        _json_cache.move_to_end(key)
        while len(_json_cache) > _JSON_CACHE_MAX:
            _json_cache.popitem(last=False)
    return stored_value, list(checked_problems)


def _read_table_rows(path: Path) -> tuple[list[str], list[list[str]], list[str]]:
    """A CSV file with a header row, returning raw cell lists without per-row dicts."""
    text, problems = read_text(path)
    if problems:
        return [], [], problems
    lines = list(csv.reader(io.StringIO(text, newline="")))
    if not lines:
        return [], [], ["has no header row"]
    header = lines[0]
    if len(set(header)) != len(header):
        return header, [], ["has a column name twice"]
    problems = [
        f"line {line_number}: {len(cells)} cells, the header has {len(header)}"
        for line_number, cells in enumerate(lines[1:], start=2)
        if len(cells) != len(header)
    ]
    if problems:
        return header, [], problems
    return header, lines[1:], []


def read_table(path: Path) -> tuple[list[str], list[dict[str, str]], list[str]]:
    """A CSV file with a header row. Rows come back only when the table has no holes."""
    header, raw_rows, problems = _read_table_rows(path)
    if problems:
        return header, [], problems
    return header, [dict(zip(header, cells)) for cells in raw_rows], []


# --- data/<norad>/ -----------------------------------------------------------


def read_frames(path: Path) -> tuple[list[Frame], list[str]]:
    text, problems = read_text(path)
    if problems:
        return [], problems
    frames: list[Frame] = []
    for row, line in enumerate(text.removesuffix("\n").split("\n") if text else []):
        parts = line.split("|")
        if len(parts) != 4:
            problems.append(f"row {row}: {len(parts)} parts instead of 4")
            continue
        time = csv_time(parts[0])
        if time is None:
            problems.append(f"row {row}: part 1 is not a time like 2026-12-18 13:05:00")
        if not HEX.fullmatch(parts[1]):
            problems.append(f"row {row}: part 2 is not hex with an even number of digits")
        if not DIGITS.fullmatch(parts[2]):
            problems.append(f"row {row}: part 3 is neither digits nor empty")
        if time is not None:
            frames.append(Frame(time_text=parts[0], time=time, observer=parts[3]))
    return frames, problems


def norad_problems(value: dict[str, Any], norad: int) -> list[str]:
    if value["norad"] != norad:
        return [f"norad is {value['norad']}, the folder is {norad}"]
    return []


def meta_problems(path: Path, norad: int, frames: list[Frame]) -> list[str]:
    meta, problems = read_checked_json(path, "meta.schema.json")
    if problems:
        return problems
    problems = norad_problems(meta, norad)
    if meta["message_count"] != len(frames):
        problems.append(f"message_count is {meta['message_count']}, frames.csv has {len(frames)} rows")
    times = [frame.time for frame in frames]
    for key, expected in (
        ("first_message_utc", min(times, default=None)),
        ("last_message_utc", max(times, default=None)),
    ):
        stated = None if meta[key] is None else json_time(meta[key])
        if stated != expected or (meta[key] is None) != (expected is None):
            problems.append(f"{key} is {meta[key]}, frames.csv says {expected}")
    return problems


def tle_epoch(line1: str) -> datetime | None:
    """The time stored in columns 19 to 32 of the first line of an orbit record."""
    try:
        two_digit_year = int(line1[18:20])
        day_of_year = float(line1[20:32])
    except ValueError:
        return None
    if not math.isfinite(day_of_year):
        return None
    # The format has two digits for the year. 57 to 99 mean 1957 to 1999.
    year = 2000 + two_digit_year if two_digit_year < 57 else 1900 + two_digit_year
    try:
        return datetime(year, 1, 1) + timedelta(days=day_of_year - 1)
    except (ValueError, OverflowError):
        return None


def tle_epoch_problems(record: dict[str, Any], where: str) -> list[str]:
    stated = json_time(record["epoch_utc"])
    inside = tle_epoch(record["line1"])
    if stated is None or inside is None:
        return [f"{where}: epoch_utc or the time inside line1 cannot be read"]
    # One second of room, because epoch_utc is rounded to the second.
    if abs(stated - inside) > timedelta(seconds=1):
        return [f"{where}: epoch_utc is {record['epoch_utc']}, line1 says {inside:%Y-%m-%dT%H:%M:%SZ}"]
    return []


def tle_history_problems(path: Path) -> list[str]:
    records, problems = read_checked_json(path, "tle_history.schema.json")
    if problems:
        return problems
    for index, record in enumerate(records):
        problems += tle_epoch_problems(record, f"record {index}")
    epochs = [record["epoch_utc"] for record in records]
    for index in range(1, len(epochs)):
        if epochs[index] <= epochs[index - 1]:
            problems.append(f"record {index}: epoch_utc is not later than in the record before")
    return problems


def quality_shift(quality: str) -> timedelta | None:
    """How far frame_utc may be from export_utc. None when the value is not allowed."""
    if quality in PLAIN_QUALITIES:
        return timedelta(0)
    match = FIXED_QUALITY.fullmatch(quality)
    if match is None or int(match.group(1)) == 0:
        return None
    return timedelta(hours=int(match.group(1)))


def _orbit_time_problems(cells: list[str], col: dict[str, int], frame: Frame) -> list[str]:
    quality = cells[col["time_quality"]]
    frame_utc_text = cells[col["frame_utc"]]
    shift = quality_shift(quality)
    if shift is None:
        return [f"time_quality is '{quality}'"]
    frame_utc = csv_time(frame_utc_text)
    if frame_utc is None:
        return [f"frame_utc is '{frame_utc_text}'"]
    if frame_utc - frame.time != shift:
        return [
            f"frame_utc is {frame_utc_text} and export_utc is {frame.time_text}, "
            f"which does not fit time_quality '{quality}'"
        ]
    return []


def _orbit_number_problems(cells: list[str], col: dict[str, int]) -> list[str]:
    problems = []
    for column, (lowest, highest) in ORBIT_NUMBER_LIMITS.items():
        text = cells[col[column]]
        value = number(text)
        too_low = value is not None and lowest is not None and value < lowest
        too_high = value is not None and highest is not None and value > highest
        if value is None or too_low or too_high:
            problems.append(f"{column} is '{text}'")
    # The only number that may be empty: the station position can be unknown.
    elev_text = cells[col["station_elev_deg"]]
    if elev_text != "" and number(elev_text) is None:
        problems.append(f"station_elev_deg is '{elev_text}'")
    return problems


def _orbit_row_problems(index: int, cells: list[str], col: dict[str, int], frame: Frame) -> list[str]:
    problems = []
    row_text = cells[col["row"]]
    export_utc = cells[col["export_utc"]]
    observer = cells[col["observer"]]
    rx_illum = cells[col["rx_illum"]]
    if whole_number(row_text) != index:
        problems.append(f"row is '{row_text}'")
    if export_utc != frame.time_text:
        problems.append(f"export_utc is '{export_utc}', frames.csv has '{frame.time_text}'")
    if observer != frame.observer:
        problems.append(f"observer is '{observer}', frames.csv has '{frame.observer}'")
    if rx_illum not in ILLUMINATIONS:
        problems.append(f"rx_illum is '{rx_illum}'")
    problems += _orbit_time_problems(cells, col, frame)
    problems += _orbit_number_problems(cells, col)
    return [f"row {index}: {problem}" for problem in problems]


def orbit_context_problems(path: Path, frames: list[Frame]) -> list[str]:
    header, rows, problems = _read_table_rows(path)
    if problems:
        return problems
    if set(header) != set(ORBIT_COLUMNS):
        return [f"the columns are {header}, the contract lists {ORBIT_COLUMNS}"]
    if len(rows) != len(frames):
        return [f"has {len(rows)} rows, frames.csv has {len(frames)}"]
    col = {name: i for i, name in enumerate(header)}
    for index, (cells, frame) in enumerate(zip(rows, frames)):
        problems += _orbit_row_problems(index, cells, col, frame)
    return problems


# --- results/<norad>/ --------------------------------------------------------


def status_problems(path: Path, norad: int) -> list[str]:
    status, problems = read_checked_json(path, "status.schema.json")
    if problems:
        return problems
    return status_rule_problems(status, norad)


def status_rule_problems(status: dict[str, Any], norad: int) -> list[str]:
    """The rules for a status that the schema cannot express."""
    problems = norad_problems(status, norad)
    if status["state"] == "not_checked":
        problems.append("state not_checked is never written: it means that there is no status.json")
    if (status["state"] == "running") != (status["stage"] is not None):
        problems.append(f"state is {status['state']} and stage is {status['stage']}")
    step, step_name = status["step"], status["step_name"]
    if status["stage"] != "pipeline" and (step is not None or step_name is not None):
        problems.append("step and step_name are filled outside of stage pipeline")
    elif (step is None) != (step_name is None) or (step is not None and STEP_NAMES.get(step) != step_name):
        problems.append(f"step is {step} and step_name is '{step_name}'")
    return problems


def read_fields(path: Path, norad: int) -> tuple[list[str] | None, list[str]]:
    """The columns that fields.json names, and the problems of that file."""
    fields, problems = read_checked_json(path, "fields.schema.json")
    if problems:
        return None, problems
    columns = [column for field in fields["fields"] for column in field["columns"]]
    return columns, norad_problems(fields, norad)


def _decoded_row_problems(
    cells: list[str], header: list[str], col: dict[str, int], frame_count: int
) -> tuple[int | None, list[str]]:
    problems = []
    frame_row_text = cells[col["frame_row"]]
    frame_row = whole_number(frame_row_text)
    if frame_row is None or not 0 <= frame_row < frame_count:
        problems.append(f"frame_row '{frame_row_text}' is not a row of frames.csv")
    quality = cells[col["time_quality"]]
    if quality_shift(quality) is None:
        problems.append(f"time_quality is '{quality}'")
    duplicate = cells[col["duplicate"]]
    if whole_number(duplicate) not in (0, 1):
        problems.append(f"duplicate is '{duplicate}'")
    frame_len_text = cells[col["frame_len"]]
    frame_len = whole_number(frame_len_text)
    if frame_len is None or frame_len < 0:
        problems.append(f"frame_len is '{frame_len_text}'")
    frame_type = cells[col["frame_type"]]
    if not FRAME_TYPE.fullmatch(frame_type):
        problems.append(f"frame_type is '{frame_type}'")
    record_index_text = cells[col["record_index"]]
    record_index = whole_number(record_index_text)
    if record_index_text != "" and (record_index is None or record_index < 0):
        problems.append(f"record_index is '{record_index_text}'")
    rx_illum = cells[col["rx_illum"]]
    if rx_illum not in ILLUMINATIONS:
        problems.append(f"rx_illum is '{rx_illum}'")
    for column, (lowest, highest) in DECODED_NUMBER_LIMITS.items():
        text = cells[col[column]]
        value = number(text)
        too_low = value is not None and lowest is not None and value < lowest
        too_high = value is not None and highest is not None and value > highest
        if value is None or too_low or too_high:
            problems.append(f"{column} is '{text}'")
    observer_idx = col["observer"]
    for idx, cell in enumerate(cells):
        if idx != observer_idx and cell in FORBIDDEN_NULL_CELLS:
            problems.append(f"{header[idx]} uses forbidden placeholder '{cell}' instead of an empty cell")
    return frame_row, problems + _decoded_time_problems(cells, col)


def _decoded_time_problems(cells: list[str], col: dict[str, int]) -> list[str]:
    frame_utc_text = cells[col["frame_utc"]]
    frame_utc = csv_time(frame_utc_text)
    if frame_utc is None:
        return [f"frame_utc is '{frame_utc_text}'"]
    record_utc_text = cells[col["record_utc"]]
    if record_utc_text == "":
        return []
    record_utc = csv_time(record_utc_text)
    if record_utc is None:
        return [f"record_utc is '{record_utc_text}'"]
    if record_utc - frame_utc > MAX_RECORD_AFTER_FRAME:
        return [f"record_utc {record_utc_text} is more than 10 minutes later than frame_utc {frame_utc_text}"]
    return []


def decoded_problems(path: Path, frame_count: int, field_columns: list[str] | None) -> list[str]:
    header, rows, problems = _read_table_rows(path)
    if problems:
        return problems
    header_set = set(header)
    missing = [column for column in DECODED_COLUMNS if column not in header_set]
    if missing:
        return [f"the fixed columns {missing} are missing"]
    if field_columns is None:
        problems.append("the columns named in fields.json were not checked: that file is missing or has problems")
    else:
        unknown = sorted(set(field_columns) - header_set)
        problems += [f"column '{column}' is named in fields.json and does not exist" for column in unknown]
    col = {name: i for i, name in enumerate(header)}
    seen: set[int | None] = set()
    for line_number, cells in enumerate(rows, start=2):
        frame_row, row_problems = _decoded_row_problems(cells, header, col, frame_count)
        seen.add(frame_row)
        problems += [f"line {line_number}: {problem}" for problem in row_problems]
    problems += [f"row {index} of frames.csv has no row here" for index in range(frame_count) if index not in seen]
    return problems


# --- whole folders -----------------------------------------------------------


def check_satellite(
    norad: int, data_dir: Path, results_dir: Path, only: set[str] | None = None
) -> list[FileResult]:
    """Checks contract files in data/<norad>/ and results/<norad>/ that exist.

    When `only` is given, only those filenames are checked (frames.csv is still
    read internally if a requested file depends on it).
    """
    def wanted(name: str) -> bool:
        return only is None or name in only

    data = data_dir / str(norad)
    results = results_dir / str(norad)
    needs_frames = any(wanted(name) for name in ("frames.csv", "meta.json", "orbit_context.csv", "decoded.csv"))
    frames: list[Frame] = []
    frames_problems: list[str] | None = None
    if needs_frames and (data / "frames.csv").is_file():
        frames, frames_problems = read_frames(data / "frames.csv")

    def with_frames(path: Path, check: Callable[[Path], list[str]]) -> FileResult:
        # These files repeat or count rows of frames.csv. Without a sound
        # frames.csv every row of them would be reported as wrong.
        if not path.is_file():
            return FileResult(path, None)
        if frames_problems is None:
            return FileResult(path, ["cannot be checked: frames.csv is missing"])
        if frames_problems:
            return FileResult(path, ["cannot be checked: frames.csv has problems"])
        return FileResult(path, check(path))

    def alone(path: Path, check: Callable[[Path], list[str]]) -> FileResult:
        return FileResult(path, check(path) if path.is_file() else None)

    out: list[FileResult] = []
    if wanted("frames.csv"):
        out.append(FileResult(data / "frames.csv", frames_problems))
    if wanted("tle_history.json"):
        out.append(alone(data / "tle_history.json", tle_history_problems))
    if wanted("meta.json"):
        out.append(with_frames(data / "meta.json", lambda path: meta_problems(path, norad, frames)))
    if wanted("orbit_context.csv"):
        out.append(with_frames(data / "orbit_context.csv", lambda path: orbit_context_problems(path, frames)))
    if wanted("status.json"):
        out.append(alone(results / "status.json", lambda path: status_problems(path, norad)))

    field_columns: list[str] | None = None
    fields_result: FileResult | None = None
    if wanted("fields.json") or wanted("decoded.csv"):
        fields_path = results / "fields.json"
        if fields_path.is_file():
            field_columns, fields_problems = read_fields(fields_path, norad)
            fields_result = FileResult(fields_path, fields_problems)
        else:
            fields_result = FileResult(fields_path, None)
    if wanted("fields.json") and fields_result is not None:
        out.append(fields_result)
    if wanted("decoded.csv"):
        out.append(with_frames(results / "decoded.csv", lambda path: decoded_problems(path, len(frames), field_columns)))
    return out


def shortlist_problems(path: Path, satellites: list[int] | None) -> list[str]:
    shortlist, problems = read_checked_json(path, "shortlist.schema.json")
    if problems:
        return problems
    for entry in shortlist["satellites"]:
        if entry["tle"] is not None:
            problems += tle_epoch_problems(entry["tle"], f"satellite {entry['norad']}")
    listed = [entry["norad"] for entry in shortlist["satellites"]]
    if satellites is None:
        problems.append("the order was not checked: satellites.json is missing or has problems")
    elif listed != satellites:
        problems.append(f"lists {listed}, satellites.json lists {satellites}")
    return problems


def check_shortlist(satellites_path: Path, shortlist_path: Path) -> list[FileResult]:
    """Checks satellites.json and data/shortlist.json, as far as they exist."""
    satellites: list[int] | None = None
    satellites_result = FileResult(satellites_path, None)
    if satellites_path.is_file():
        satellites, problems = read_checked_json(satellites_path, "satellites.schema.json")
        satellites_result = FileResult(satellites_path, problems)
        if problems:
            satellites = None
    shortlist_result = FileResult(shortlist_path, None)
    if shortlist_path.is_file():
        shortlist_result = FileResult(shortlist_path, shortlist_problems(shortlist_path, satellites))
    return [satellites_result, shortlist_result]
