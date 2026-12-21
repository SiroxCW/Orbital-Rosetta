"""Reads the two contract files the pipeline starts from.

Formats: contracts/README.md, section 4 (`frames.csv`, `orbit_context.csv`).
"""

import csv
import json
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from backend.pipeline.errors import PipelineError

REPO_ROOT = Path(__file__).resolve().parents[2]
CSV_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
ORBIT_COLUMNS = (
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
)


@dataclass(frozen=True)
class Message:
    """One row of frames.csv together with its row of orbit_context.csv."""

    row: int
    raw: bytes
    observer: str
    frame_utc: datetime
    # The cells of orbit_context.csv as text, so they can be copied unchanged.
    orbit: dict[str, str]

    @property
    def time_quality(self) -> str:
        return self.orbit["time_quality"]

    @property
    def time_trusted(self) -> bool:
        """False for `bad` and `unchecked`: such rows stay out of anything that depends on time."""
        return self.time_quality == "ok" or self.time_quality.startswith("fixed_")

    @property
    def illumination(self) -> str:
        return self.orbit["rx_illum"]


def data_folder(norad: int) -> Path:
    return Path(os.environ.get("ROSETTA_DATA_DIR") or REPO_ROOT / "data") / str(norad)


def read_frames(path: Path) -> list[tuple[bytes, str]]:
    """The message bytes and the station of every row, in file order."""
    if not path.is_file():
        raise PipelineError(f"{path} does not exist. Run the download first.")
    frames = []
    with path.open(encoding="utf-8") as file:
        for row, raw_line in enumerate(file):
            line = raw_line.rstrip("\r\n")
            parts = line.split("|")
            if len(parts) != 4:
                raise PipelineError(f"{path} row {row} has {len(parts)} parts instead of 4.")
            try:
                frames.append((bytes.fromhex(parts[1]), parts[3]))
            except ValueError:
                raise PipelineError(f"{path} row {row}: the message is not hex.") from None
    return frames


def read_orbit_rows(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        raise PipelineError(f"{path} does not exist. Run the orbit calculation first.")
    with path.open(encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        missing = [column for column in ORBIT_COLUMNS if column not in (reader.fieldnames or [])]
        if missing:
            raise PipelineError(f"{path} has no column {', '.join(missing)}.")
        return list(reader)


def _parse_frame_utc(text: str) -> datetime:
    if len(text) != 19 or text[10] != " ":
        raise ValueError(text)
    return datetime.fromisoformat(text)


def to_message(row: int, frame: tuple[bytes, str], orbit: dict[str, str], path: Path) -> Message:
    try:
        stated_row = float(orbit["row"])
        frame_utc = _parse_frame_utc(orbit["frame_utc"])
    except (TypeError, ValueError):
        raise PipelineError(f"{path} line {row + 2}: row or frame_utc cannot be read.") from None
    if stated_row != row:
        raise PipelineError(f"{path} line {row + 2} is about row {orbit['row']}, expected row {row}.")
    return Message(row=row, raw=frame[0], observer=frame[1], frame_utc=frame_utc, orbit=orbit)


def read_messages(norad: int) -> list[Message]:
    """Every message with its orbit context, linked by row number and never by time."""
    folder = data_folder(norad)
    frames = read_frames(folder / "frames.csv")
    orbit_path = folder / "orbit_context.csv"
    orbit_rows = read_orbit_rows(orbit_path)
    if len(orbit_rows) != len(frames):
        raise PipelineError(
            f"frames.csv has {len(frames)} messages and orbit_context.csv has {len(orbit_rows)} rows. "
            "Run the orbit calculation again."
        )
    return [to_message(row, frame, orbit, orbit_path) for row, (frame, orbit) in enumerate(zip(frames, orbit_rows))]


def read_satellite_name(norad: int) -> str | None:
    """The satellite's name from meta.json, or None when the file is missing or holds no name.

    The contract allows the pipeline this one key of meta.json, and only as
    the `satellite` of fields.json. The name is never given to the model.
    """
    path = data_folder(norad) / "meta.json"
    try:
        name = json.loads(path.read_text(encoding="utf-8"))["name"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(name, str) or not name.strip():
        return None
    return name.strip()
