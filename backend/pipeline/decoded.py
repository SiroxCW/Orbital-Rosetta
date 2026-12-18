"""Step 5: results/<norad>/decoded.csv, one row per message, linked by `frame_row`."""

from pathlib import Path

from backend.pipeline.candidates import decode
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
    rows = []
    for item, label in zip(parsed, labels):
        cells = fixed_cells(item, label)
        for column, by_row in values.items():
            if item.message.row in by_row:
                cells[column] = by_row[item.message.row]
        rows.append(cells)
    write_table(path, FIXED_COLUMNS + list(values), rows)


def as_text(value: float) -> str:
    return str(int(value)) if value == int(value) else f"{value:.6g}"


def decoded_values(parsed: list[Parsed], labels: list[str], columns: list[DecodedColumn]) -> dict[str, dict[int, str]]:
    """The value of every identified field in every message of its type, duplicates included."""
    values: dict[str, dict[int, str]] = {column.column: {} for column in columns}
    by_label: dict[str, list[DecodedColumn]] = {}
    for column in columns:
        by_label.setdefault(column.label, []).append(column)
    for item, label in zip(parsed, labels):
        for column in by_label.get(label, []):
            raw = decode(item.payload, column.offset, column.kind)
            values[column.column][item.message.row] = as_text(raw * column.factor)
    return values
