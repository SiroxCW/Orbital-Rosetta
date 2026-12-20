"""Step 5: results/<norad>/decoded.csv, one row per message, linked by `frame_row`."""

from pathlib import Path
from typing import Literal

from backend.pipeline.candidates import kind_width
from backend.pipeline.framing import Parsed
from backend.pipeline.outputs import write_table
from backend.pipeline.physics import DecodedColumn

FIXED_COLUMNS = [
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
COPIED_FROM_ORBIT = ("frame_utc", "time_quality", "rx_illum", "rx_lat", "rx_lon", "rx_alt_km")


def fixed_cells(parsed: Parsed, label: str) -> dict[str, str]:
    message = parsed.message
    cells = {
        "frame_row": str(message.row),
        "observer": message.observer,
        "duplicate": "1" if parsed.duplicate else "0",
        "frame_len": str(parsed.frame_length),
        "frame_type": label,
    }
    cells.update({column: message.orbit[column] for column in COPIED_FROM_ORBIT})
    return cells


def write_decoded(path: Path, parsed: list[Parsed], labels: list[str], values: dict[str, dict[int, str]]) -> None:
    """Writes every message as one row.

    `values` holds the decoded columns: column name -> {row in frames.csv: value}.
    A message without a value in a column gets an empty cell.
    """
    by_message_row: dict[int, dict[str, str]] = {}
    for column, by_row in values.items():
        for frame_row, cell in by_row.items():
            by_message_row.setdefault(frame_row, {})[column] = cell
    rows = []
    for item, label in zip(parsed, labels):
        cells = fixed_cells(item, label)
        extra = by_message_row.get(item.message.row)
        if extra is not None:
            cells.update(extra)
        rows.append(cells)
    write_table(path, FIXED_COLUMNS + list(values), rows)


def as_text(value: float) -> str:
    return str(int(value)) if value == int(value) else f"{value:.6g}"


def decoded_values(parsed: list[Parsed], labels: list[str], columns: list[DecodedColumn]) -> dict[str, dict[int, str]]:
    """The value of every identified field in every message of its type, duplicates included."""
    values: dict[str, dict[int, str]] = {column.column: {} for column in columns}
    by_label: dict[str, list[tuple[DecodedColumn, int, Literal["big", "little"], bool]]] = {}
    for column in columns:
        byte_order: Literal["big", "little"] = "big" if column.kind.endswith("BE") else "little"
        spec = (column, kind_width(column.kind), byte_order, column.kind.startswith("i"))
        by_label.setdefault(column.label, []).append(spec)
    for item, label in zip(parsed, labels):
        payload = item.payload
        row = item.message.row
        for column, width, byte_order, signed in by_label.get(label, ()):
            raw = int.from_bytes(payload[column.offset : column.offset + width], byte_order, signed=signed)
            values[column.column][row] = as_text(raw * column.factor)
    return values
