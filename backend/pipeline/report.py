"""Step 5: results/<norad>/report.md, the plain-language summary of a run."""

from pathlib import Path
from typing import Any

from backend.pipeline.candidates import MessageType, kind_width
from backend.pipeline.outputs import DATA_CREDIT, json_time, utc_now, write_text

CAVEAT = (
    "These fields are hypotheses that the data supports. Only the satellite's team can confirm them. "
    "No documentation was consulted."
)


def record_label(field: dict[str, Any]) -> str:
    return field["record"].split(" ")[0]


def field_table(fields: list[dict[str, Any]]) -> list[str]:
    if not fields:
        return ["No field passed a test in this run."]
    lines = [
        "| Field | Where | Type | Unit | Formula | Confidence | Evidence independent |",
        "|---|---|---|---|---|---|---|",
    ]
    for field in fields:
        where = f"{record_label(field)}, offset {field['offset']}"
        cells = (field["name"], where, field["type"], field["unit"], field["formula"], field["confidence"])
        lines.append("| " + " | ".join(str(cell).replace("|", "/") for cell in cells) + f" | {field['independent']} |")
    return lines


def evidence_list(fields: list[dict[str, Any]]) -> list[str]:
    return [f"- **{field['name']}** ({', '.join(field['columns'])}): {field['evidence']}" for field in fields]


def unexplained_bytes(message_type: MessageType, fields: list[dict[str, Any]]) -> int:
    explained: set[int] = set()
    for field in fields:
        if record_label(field) == message_type.label:
            explained.update(range(field["offset"], field["offset"] + kind_width(field["type"])))
    return message_type.length - len(explained)


def unknown_list(types: list[MessageType], fields: list[dict[str, Any]], labels: list[str]) -> list[str]:
    lines = [
        f"- Type {message_type.label}: {unexplained_bytes(message_type, fields)} of {message_type.length} "
        f"payload bytes have no identified field ({len(message_type.members)} messages)."
        for message_type in types
    ]
    analysed = {message_type.label for message_type in types}
    others = sum(label not in analysed for label in labels)
    if others:
        lines.append(f"- {others} messages belong to types that were not analysed: text or too few messages.")
    lines.append("- Values without a physical signature, such as flags and settings, cannot be identified by these tests.")
    return lines


def write_report(
    path: Path,
    satellite: str,
    norad: int,
    layout_notes: list[str],
    test_notes: list[str],
    types: list[MessageType],
    labels: list[str],
    fields: list[dict[str, Any]],
    model_note: str,
    decoder_note: str,
) -> None:
    """`model_note` names the model that judged. `decoder_note` says whether a decoder file exists and how its test ended."""
    lines = [
        f"# Decoding report: {satellite} ({norad})",
        "",
        f"Made {json_time(utc_now())} by Orbital Rosetta from {len(labels)} recorded messages. {DATA_CREDIT}",
        "",
        CAVEAT,
        "",
        f"{model_note} The model named and judged what code had measured.",
        "",
        "## Fields",
        "",
        *field_table(fields),
        "",
        "## Evidence",
        "",
        *(evidence_list(fields) or ["None."]),
        "",
        "## How the messages are built",
        "",
        *[f"- {note}." for note in layout_notes],
        "",
        "## Tests that were run",
        "",
        *[f"- {note}" for note in test_notes],
        "",
        "## What stayed unknown",
        "",
        *unknown_list(types, fields, labels),
        "",
        "## Decoder",
        "",
        decoder_note,
    ]
    write_text(path, "\n".join(lines) + "\n")
