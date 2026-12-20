"""File I/O for Orbital Rosetta orbit calculations."""

from __future__ import annotations

import csv
import json
import math
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

ORBIT_CONTEXT_HEADER: list[str] = [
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


@dataclass(frozen=True, slots=True)
class FrameRow:
    """Single message row parsed from frames.csv."""

    row: int
    export_utc: str
    dt_utc: datetime
    observer: str


@dataclass(frozen=True, slots=True)
class TleRecord:
    """Single TLE entry parsed from tle_history.json."""

    epoch_utc: datetime
    line1: str
    line2: str
    source: str


@dataclass(frozen=True, slots=True)
class OrbitContextRow:
    """Single output row for orbit_context.csv."""

    row: int
    export_utc: str
    observer: str
    frame_utc: str
    rx_illum: str
    rx_lat: float
    rx_lon: float
    rx_alt_km: float
    mag_expected_nt: float
    station_elev_deg: float | None
    tle_age_days: float
    time_quality: str


def resolve_data_dir() -> Path:
    """Return ROSETTA_DATA_DIR when set and non-empty, else Path('data')."""
    env_dir = os.environ.get("ROSETTA_DATA_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return Path("data")


def _parse_fixed_utc(ts: object, separator: str, suffix: str, label: str) -> datetime:
    expected_len = 19 + len(suffix)
    if (
        not isinstance(ts, str)
        or len(ts) != expected_len
        or (suffix and not ts.endswith(suffix))
        or ts[4] != "-"
        or ts[7] != "-"
        or ts[10] != separator
        or ts[13] != ":"
        or ts[16] != ":"
    ):
        raise ValueError(f"Invalid {label}: {ts!r}")
    core = ts[:19]
    if not (
        core[0:4].isascii()
        and core[0:4].isdigit()
        and core[5:7].isascii()
        and core[5:7].isdigit()
        and core[8:10].isascii()
        and core[8:10].isdigit()
        and core[11:13].isascii()
        and core[11:13].isdigit()
        and core[14:16].isascii()
        and core[14:16].isdigit()
        and core[17:19].isascii()
        and core[17:19].isdigit()
    ):
        raise ValueError(f"Invalid {label}: {ts!r}")
    try:
        return datetime(
            int(core[0:4]),
            int(core[5:7]),
            int(core[8:10]),
            int(core[11:13]),
            int(core[14:16]),
            int(core[17:19]),
            tzinfo=timezone.utc,
        )
    except ValueError as exc:
        raise ValueError(f"Invalid {label}: {ts!r}") from exc


def _parse_csv_utc(ts: str) -> datetime:
    """Parse strict ``YYYY-MM-DD HH:MM:SS`` UTC timestamp."""
    return _parse_fixed_utc(ts, " ", "", "UTC timestamp (expected YYYY-MM-DD HH:MM:SS)")


def _parse_json_utc(ts: object) -> datetime:
    """Parse strict ``YYYY-MM-DDTHH:MM:SSZ`` UTC timestamp."""
    return _parse_fixed_utc(ts, "T", "Z", "JSON UTC timestamp (expected YYYY-MM-DDTHH:MM:SSZ)")


_ALLOWED_ILLUM = frozenset({"sunlit", "penumbra", "eclipse"})


def read_frames(path: Path) -> list[FrameRow]:
    """Read pipe-separated ``frames.csv`` without header."""
    if not path.is_file():
        raise ValueError(f"Frames file not found: {path}")
    rows: list[FrameRow] = []
    with path.open("r", encoding="utf-8", newline="") as fh:
        for row_idx, raw_line in enumerate(fh):
            line = raw_line.rstrip("\r\n")
            parts = line.split("|")
            if len(parts) != 4:
                raise ValueError(
                    f"Invalid frames.csv row {row_idx}: expected 4 pipe-separated parts, got {len(parts)}"
                )
            export_utc = parts[0]
            dt_utc = _parse_csv_utc(export_utc)
            observer = parts[3]
            rows.append(
                FrameRow(
                    row=row_idx,
                    export_utc=export_utc,
                    dt_utc=dt_utc,
                    observer=observer,
                )
            )
    if not rows:
        raise ValueError(f"Frames file is empty: {path}")
    return rows


def read_tle_history(path: Path) -> list[TleRecord]:
    """Read ``tle_history.json`` into validated ``TleRecord`` instances."""
    if not path.is_file():
        raise ValueError(f"TLE history file not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in TLE history file {path}: {exc}") from exc

    if not isinstance(raw, list) or not raw:
        raise ValueError(f"TLE history must be a non-empty JSON array: {path}")

    records: list[TleRecord] = []
    for idx, entry in enumerate(raw):
        if not isinstance(entry, dict):
            raise ValueError(f"TLE entry {idx} must be a JSON object")
        epoch_utc = _parse_json_utc(entry.get("epoch_utc"))
        line1 = entry.get("line1")
        line2 = entry.get("line2")
        source = entry.get("source")
        if not isinstance(line1, str) or not line1.strip():
            raise ValueError(f"TLE entry {idx} has invalid line1")
        if not isinstance(line2, str) or not line2.strip():
            raise ValueError(f"TLE entry {idx} has invalid line2")
        if not isinstance(source, str):
            raise ValueError(f"TLE entry {idx} has invalid source")
        records.append(
            TleRecord(
                epoch_utc=epoch_utc,
                line1=line1,
                line2=line2,
                source=source,
            )
        )
    return records


def _format_float(
    value: float,
    decimals: int,
    *,
    non_negative: bool = False,
    min_val: float | None = None,
    max_val: float | None = None,
) -> str:
    """Format a finite float cleanly with ``.`` decimal separator and no ``-0.0``."""
    if not math.isfinite(value):
        raise ValueError(f"Non-finite numeric output value: {value!r}")
    if non_negative and value < 0.0:
        raise ValueError(f"Expected non-negative value, got {value!r}")
    rounded = round(value, decimals)
    if rounded == 0.0:
        rounded = 0.0
    if (min_val is not None and rounded < min_val) or (max_val is not None and rounded > max_val):
        raise ValueError(f"Numeric output value {rounded!r} out of bounds [{min_val}, {max_val}]")
    return f"{rounded:.{decimals}f}"


def write_orbit_context(path: Path, rows: list[OrbitContextRow]) -> None:
    """Atomically write ``orbit_context.csv`` with UTF-8 encoding and ``\\n`` endings."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            dir=path.parent,
            prefix=".orbit_context_",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)
            writer = csv.writer(tmp_file, lineterminator="\n")
            writer.writerow(ORBIT_CONTEXT_HEADER)
            for item in rows:
                if item.rx_illum not in _ALLOWED_ILLUM:
                    raise ValueError(f"Invalid rx_illum value: {item.rx_illum!r}")
                elev_str = (
                    ""
                    if item.station_elev_deg is None
                    else _format_float(item.station_elev_deg, 3, min_val=-90.0, max_val=90.0)
                )
                writer.writerow(
                    [
                        item.row,
                        item.export_utc,
                        item.observer,
                        item.frame_utc,
                        item.rx_illum,
                        _format_float(item.rx_lat, 3, min_val=-90.0, max_val=90.0),
                        _format_float(item.rx_lon, 3, min_val=-180.0, max_val=180.0),
                        _format_float(item.rx_alt_km, 3),
                        _format_float(item.mag_expected_nt, 1, non_negative=True),
                        elev_str,
                        _format_float(item.tle_age_days, 3, non_negative=True),
                        item.time_quality,
                    ]
                )
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise
