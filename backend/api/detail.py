"""What the detail view of one satellite needs beyond the contract calls.

These answers are internal to the API and the detail view (contracts/README.md,
section 5, last point). Nobody else may rely on their shape.
"""

import csv
import itertools
import math
import threading
from collections import OrderedDict
from collections.abc import Callable
from datetime import UTC
from pathlib import Path
from typing import Any

from backend.api.errors import ApiError
from backend.api.runs import Runs
from backend.api.satellites import Satellite, Source, list_entry, read_own_json, read_satellite, shortlist_entries
from backend.api.settings import Settings
from backend.api.sun import subsolar_point
from backend.check.checks import csv_time

Column = list[float | int | str | None]
Table = dict[str, Column]

# Parsed files, kept as long as the file on disk does not change. A decoded.csv
# of 25,000 rows takes about a second to parse and the page asks for it often.
_CACHE_MAX_ENTRIES = 64
_CacheKey = tuple[Path, Callable[[Path], Any]]
_cache: OrderedDict[_CacheKey, tuple[tuple[int, int, int], Any]] = OrderedDict()
_cache_lock = threading.Lock()


def cached(path: Path, load: Callable[[Path], Any]) -> Any:
    try:
        stat = path.stat()
    except FileNotFoundError as error:
        raise ApiError(404, f"There is no {path.name} for this satellite yet.") from error
    stamp = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
    key: _CacheKey = (path, load)
    with _cache_lock:
        hit = _cache.get(key)
        if hit is not None and hit[0] == stamp:
            _cache.move_to_end(key)
            return hit[1]
    value = load(path)
    with _cache_lock:
        _cache[key] = (stamp, value)
        _cache.move_to_end(key)
        while len(_cache) > _CACHE_MAX_ENTRIES:
            _cache.popitem(last=False)
    return value


def data_file(settings: Settings, norad: int, name: str) -> Path:
    return settings.data_dir / str(norad) / name


def source_folder(settings: Settings, norad: int, source: Source) -> Path:
    folder = settings.reference_dir if source == "reference" else settings.results_dir
    return folder / str(norad)


def sources(settings: Settings, norad: int) -> dict[Source, bool]:
    """Whose result is there to look at: the pipeline's, and one made by hand."""
    return {
        "pipeline": (source_folder(settings, norad, "pipeline") / "fields.json").is_file(),
        "reference": (source_folder(settings, norad, "reference") / "fields.json").is_file(),
    }


def shown_source(
    settings: Settings,
    satellite: Satellite,
    wanted: str | None,
    available: dict[Source, bool] | None = None,
) -> Source:
    """Whose result the detail view shows. The reader may pick either one
    that is there. Without a pick, or when the pick is not there (a new run
    removes the old result), it is the one the app shows by itself."""
    if available is None:
        available = sources(settings, satellite.status["norad"])
    if wanted == "pipeline" and available["pipeline"]:
        return "pipeline"
    if wanted == "reference" and available["reference"]:
        return "reference"
    return satellite.source


def result_file(settings: Settings, runs: Runs, norad: int, name: str, wanted: str | None) -> Path:
    """A result file of the satellite: from the app's own results or from the
    result made by hand, whichever is shown."""
    satellite = read_satellite(settings, runs, norad)
    return source_folder(settings, norad, shown_source(settings, satellite, wanted)) / name


def existing(path: Path, shown: str) -> Path:
    if not path.is_file():
        raise ApiError(404, f"There is no {shown} for this satellite yet.")
    return path


# --- tables ------------------------------------------------------------------


TEXT_COLUMNS = frozenset(
    {
        "export_utc",
        "frame_utc",
        "record_utc",
        "observer",
        "time_quality",
        "rx_illum",
        "frame_type",
        "record_type",
    }
)


def typed_column(cells: list[str]) -> Column:
    """Numbers where every filled cell is a number, otherwise text. An empty
    cell means "no value" (contracts/README.md, section 2)."""
    numbers: Column = []
    for cell in cells:
        if cell == "":
            numbers.append(None)
            continue
        # Python float/int accept PEP 515 underscores ("1_0" -> 10) and whitespace,
        # which are not contract numbers and corrupt labels like frame_type="1_0".
        if "_" in cell or cell != cell.strip():
            return [item or None for item in cells]
        try:
            numbers.append(int(cell))
            continue
        except ValueError:
            pass
        try:
            value = float(cell)
        except ValueError:
            return [item or None for item in cells]
        if not math.isfinite(value):
            return [item or None for item in cells]
        numbers.append(int(value) if value.is_integer() else value)
    return numbers


def read_table(path: Path) -> Table:
    """A CSV file with a header row, as one list per column."""
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader, None)
        if header is None:
            raise ApiError(500, f"{path.name} is empty: it has no header row.")
        columns: list[list[str]] = [[] for _ in header]
        expected = len(header)
        for number, row in enumerate(reader, start=2):
            if len(row) != expected:
                raise ApiError(500, f"{path.name}, line {number}: {len(row)} cells, the header has {expected}.")
            for col, cell in zip(columns, row):
                col.append(cell)
    return {
        name: ([item or None for item in col] if name in TEXT_COLUMNS else typed_column(col))
        for name, col in zip(header, columns)
    }


def table_answer(path: Path) -> dict[str, Any]:
    table: Table = cached(path, read_table)
    row_count = len(next(iter(table.values()))) if table else 0
    return {"row_count": row_count, "columns": table}


def decoded_answer(settings: Settings, runs: Runs, norad: int, wanted: str | None = None) -> dict[str, Any]:
    return table_answer(existing(result_file(settings, runs, norad, "decoded.csv", wanted), "decoded.csv"))


def sun_positions(path: Path, times: Column) -> dict[str, list[float]]:
    """Where the sun stood over the Earth at each receive time."""
    latitudes: list[float] = []
    longitudes: list[float] = []
    seen: dict[str, tuple[float, float]] = {}
    for row, text in enumerate(times):
        if isinstance(text, str) and text in seen:
            lat, lon = seen[text]
            latitudes.append(lat)
            longitudes.append(lon)
            continue
        moment = csv_time(text) if isinstance(text, str) else None
        if moment is None:
            raise ApiError(500, f"{path.name}, row {row}: frame_utc {text!r} is not a UTC time.")
        latitude, longitude = subsolar_point(moment.replace(tzinfo=UTC))
        lat, lon = round(latitude, 2), round(longitude, 2)
        seen[text] = (lat, lon)
        latitudes.append(lat)
        longitudes.append(lon)
    return {"lat": latitudes, "lon": longitudes}


def read_orbit(path: Path) -> dict[str, Any]:
    table = read_table(path)
    if "frame_utc" not in table:
        raise ApiError(500, f"{path.name} has no column frame_utc.")
    times = table["frame_utc"]
    return {"row_count": len(times), "columns": table, "sun": sun_positions(path, times)}


def orbit_answer(settings: Settings, norad: int) -> dict[str, Any]:
    """orbit_context.csv, and for the day and night shading the sun's position per row."""
    path = existing(data_file(settings, norad, "orbit_context.csv"), "orbit_context.csv")
    return cached(path, read_orbit)


# --- single messages ---------------------------------------------------------


def read_frame_lines(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    return text.removesuffix("\n").split("\n") if text else []


def frame_lines(settings: Settings, norad: int) -> list[str]:
    path = existing(data_file(settings, norad, "frames.csv"), "frames.csv")
    return cached(path, read_frame_lines)


def frame_parts(lines: list[str], row: int) -> list[str]:
    parts = lines[row].split("|")
    if len(parts) != 4:
        raise ApiError(500, f"frames.csv, row {row}: {len(parts)} parts instead of 4.")
    return parts


def frame_answer(settings: Settings, norad: int, row_text: str) -> dict[str, Any]:
    """One message as it was received: row `row` of frames.csv."""
    lines = frame_lines(settings, norad)
    if len(row_text) > 12 or not (row_text.isascii() and row_text.isdigit()) or int(row_text) >= len(lines):
        raise ApiError(404, f"frames.csv has no row {row_text}. It has {len(lines)} rows, counted from 0.")
    parts = frame_parts(lines, int(row_text))
    return {
        "row": int(row_text),
        "received": parts[0],
        "hex": parts[1],
        "observation_id": parts[2] or None,
        "observer": parts[3],
    }


# --- example messages as text ------------------------------------------------

# Stands for a byte that is not a printable character.
NOT_PRINTABLE = "·"


def as_text(message: bytes) -> str:
    """The bytes read as text: letters, digits, signs and spaces as they are,
    every other byte as a dot in mid height. One character per byte."""
    return "".join(chr(byte) if 0x20 <= byte <= 0x7E else NOT_PRINTABLE for byte in message)


def example_rows(messages: list[str], count: int) -> list[int]:
    """Rows spread over the whole file, each with a different message. Fewer
    than `count` when the file does not hold that many different messages."""
    if not messages:
        return []
    last = len(messages) - 1
    starts = sorted({round(index * last / max(count - 1, 1)) for index in range(count)})
    taken: set[str] = set()
    rows: list[int] = []
    for start in starts:
        # The message at the start may be a copy of one already taken.
        for row in itertools.chain(range(start, len(messages)), range(start)):
            if messages[row] not in taken:
                taken.add(messages[row])
                rows.append(row)
                break
    return sorted(rows)


def _build_examples(path: Path) -> dict[str, Any]:
    lines: list[str] = cached(path, read_frame_lines)
    parts = [frame_parts(lines, row) for row in range(len(lines))]
    messages = []
    for row in example_rows([part[1].lower() for part in parts], 3):
        received, hex_text, _observation, observer = parts[row]
        try:
            message = bytes.fromhex(hex_text)
        except ValueError as error:
            raise ApiError(500, f"frames.csv, row {row}: the message is not hex ({error}).") from error
        messages.append(
            {
                "row": row,
                "received": received,
                "observer": observer,
                "byte_count": len(message),
                "text": as_text(message),
            }
        )
    return {"message_count": len(lines), "messages": messages}


def examples_answer(settings: Settings, norad: int) -> dict[str, Any]:
    """Three messages of the satellite read as text. They show what it sends
    when the pipeline found nothing to decode."""
    path = existing(data_file(settings, norad, "frames.csv"), "frames.csv")
    return cached(path, _build_examples)


# --- texts and files ---------------------------------------------------------


def text_answer(settings: Settings, runs: Runs, norad: int, name: str, wanted: str | None = None) -> dict[str, Any]:
    path = existing(result_file(settings, runs, norad, name, wanted), name)
    return {"text": path.read_text(encoding="utf-8")}


def decoder_file(settings: Settings, runs: Runs, norad: int, wanted: str | None = None) -> Path:
    return existing(result_file(settings, runs, norad, "decoder.ksy", wanted), "decoder.ksy")


def run_log_file(settings: Settings, norad: int) -> Path:
    """The log of the app's own run. It is shown next to the run's status
    while the result below it is one that was made by hand."""
    return settings.results_dir / str(norad) / "log.md"


def run_log_answer(settings: Settings, norad: int) -> dict[str, Any]:
    return {"text": existing(run_log_file(settings, norad), "log.md of a run").read_text(encoding="utf-8")}


# --- the overview ------------------------------------------------------------


def reference_generated(settings: Settings, norad: int) -> str | None:
    """When the result made by hand was made. None when there is none that can be read."""
    path = source_folder(settings, norad, "reference") / "fields.json"
    fields, _problem = read_own_json(path, "fields.schema.json", f"reference/{norad}/fields.json", norad)
    return None if fields is None else fields["generated"]


def detail_answer(settings: Settings, runs: Runs, norad: int, wanted: str | None = None) -> dict[str, Any]:
    """The small things in one answer: the page asks for it every 2 seconds
    while a run goes on, so the fields appear as the pipeline finds them.
    `wanted` is the result the reader picked: "pipeline" or "reference"."""
    satellite = read_satellite(settings, runs, norad)
    available = sources(settings, norad)
    shown = shown_source(settings, satellite, wanted, available)
    results = source_folder(settings, norad, shown)
    if shown == satellite.source and satellite.fields is not None:
        fields = satellite.fields
        fields_problem = None
    else:
        prefix = "reference" if shown == "reference" else "results"
        shown_name = f"{prefix}/{norad}/fields.json"
        fields, fields_problem = read_own_json(results / "fields.json", "fields.schema.json", shown_name, norad)
    if not available["reference"]:
        ref_generated = None
    elif shown == "reference" and fields is not None:
        ref_generated = fields["generated"]
    elif satellite.source == "reference" and satellite.fields is not None:
        ref_generated = satellite.fields["generated"]
    else:
        ref_generated = reference_generated(settings, norad)
    # The status above a result made by hand belongs to a run of the app.
    under_own_status = (
        shown == "reference" and satellite.source == "reference" and satellite.status["state"] != "decoded"
    )
    return {
        "satellite": list_entry(norad, satellite, shortlist_entries(settings).get(norad)),
        "status": satellite.status,
        # Whose result `fields` and `has` describe, and what else there is to pick.
        "shown": shown,
        "sources": available,
        "reference_generated": ref_generated,
        "fields": fields,
        "fields_problem": fields_problem or (satellite.reference_problem if fields is None else None),
        "has": {
            "frames": data_file(settings, norad, "frames.csv").is_file(),
            "orbit": data_file(settings, norad, "orbit_context.csv").is_file(),
            "decoded": (results / "decoded.csv").is_file(),
            "log": (results / "log.md").is_file(),
            "report": (results / "report.md").is_file(),
            "decoder": (results / "decoder.ksy").is_file(),
            "run_log": under_own_status and run_log_file(settings, norad).is_file(),
        },
    }
