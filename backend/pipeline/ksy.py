"""Step 5: results/<norad>/decoder.ksy, the identified fields as a Kaitai Struct file.

The file describes one received message: the AX.25 radio header, then the
payload. It names only the fields that passed a test. All other bytes stay
without a name. Whether the file is right is not decided here: step 6
compiles it and compares what it decodes with decoded.csv.

Messages without a radio header are not described yet. Fields found in them
are in fields.json and decoded.csv, but not in this file.
"""

import json
from dataclasses import dataclass
from typing import Any

from backend.pipeline.candidates import kind_width
from backend.pipeline.framing import CHECKSUM_LENGTH, Parsed
from backend.pipeline.message_types import base_label, has_no_header
from backend.pipeline.outputs import DATA_CREDIT
from backend.pipeline.physics import DecodedColumn

KAITAI_TYPES = {
    "u8": "u1",
    "i8": "s1",
    "u16 LE": "u2le",
    "u16 BE": "u2be",
    "i16 LE": "s2le",
    "i16 BE": "s2be",
    "u32 LE": "u4le",
    "u32 BE": "u4be",
}
# Kaitai Struct has no type of three bytes, so such a value is put together from single bytes.
SHIFTS_OF_THREE_BYTES = {"u24 LE": (0, 8, 16), "u24 BE": (16, 8, 0)}
# The part that is the same for every satellite: an AX.25 radio header, then the payload.
HEADER_LINES = [
    "seq:",
    "  - id: addresses",
    "    type: address",
    "    repeat: until",
    '    repeat-until: "_.is_last"',
    '    doc: "AX.25 radio header: the call signs of receiver, sender and relays."',
    "  - id: control",
    "    type: u1",
    "  - id: protocol",
    "    type: u1",
    "  - id: payload",
    "    type: payload",
    "    size-eos: true",
    "instances:",
    "  is_telemetry:",
    '    value: "addresses.size >= 2 and control == 0x03 and protocol == 0xf0"',
    '    doc: "True for an AX.25 message of the kind that carries telemetry."',
    "types:",
    "  address:",
    "    seq:",
    "      - id: call_sign_shifted",
    "        size: 6",
    "      - id: last_byte",
    "        type: u1",
    "    instances:",
    "      is_last:",
    '        value: "(last_byte & 1) == 1"',
]


@dataclass(frozen=True)
class TypeLayout:
    """What sets one type of message apart from the others, and the fields identified in it."""

    label: str
    length: int
    # (offset in the payload, value) of every byte that marks this type.
    markers: list[tuple[int, int]]
    # Some messages of this type ended with a checksum, so two more bytes may follow the payload.
    checksum_seen: bool
    columns: list[DecodedColumn]


def decoder_id(norad: int) -> str:
    return f"rosetta_{norad}"


def type_layouts(
    parsed: list[Parsed], labels: list[str], markers: dict[str, list[int]], columns: list[DecodedColumn]
) -> list[TypeLayout]:
    """One layout for every message type with a radio header that holds an identified field.

    `markers` holds, for the label of a length group, the offsets of its marker bytes.
    """
    members: dict[str, list[Parsed]] = {column.label: [] for column in columns if not has_no_header(column.label)}
    for item, label in zip(parsed, labels):
        if label in members:
            members[label].append(item)
    layouts = []
    for label, group in sorted(members.items()):
        length = len(group[0].payload)
        layouts.append(
            TypeLayout(
                label=label,
                length=length,
                markers=[(offset, group[0].payload[offset]) for offset in markers.get(base_label(group[0]), [])],
                checksum_seen=any(item.had_checksum for item in group),
                columns=[column for column in columns if column.label == label],
            )
        )
    return layouts


def quoted(text: str) -> str:
    """A string for a YAML file. Every JSON string is also a YAML string."""
    return json.dumps(" ".join(text.split()))


def type_condition(layout: TypeLayout) -> str:
    """The Kaitai expression that is true for the messages of this type."""
    sizes = [layout.length] + ([layout.length + CHECKSUM_LENGTH] if layout.checksum_seen else [])
    size_test = " or ".join(f"_io.size == {size}" for size in sizes)
    marker_tests = "".join(f" and marker_{offset} == {value}" for offset, value in layout.markers)
    return f"_root.is_telemetry and ({size_test}){marker_tests}"


def payload_lines(layouts: list[TypeLayout]) -> list[str]:
    """The type `payload`: decides which type of message it is and reads it as that type."""
    lines = ["  payload:", "    instances:"]
    for offset in sorted({offset for layout in layouts for offset, _ in layout.markers}):
        lines += [f"      marker_{offset}:", f"        pos: {offset}", "        type: u1"]
    for layout in layouts:
        lines += [
            f"      is_{layout.label}:",
            f"        value: {quoted(type_condition(layout))}",
            f"      {layout.label}:",
            "        pos: 0",
            f"        type: {layout.label}",
            f"        if: is_{layout.label}",
        ]
    return lines


def _unique_helper(base: str, taken: set[str]) -> str:
    candidate = base
    while candidate in taken:
        candidate = f"{candidate}_"
    taken.add(candidate)
    return candidate


def raw_lines(name: str, offset: int, kind: str, taken: set[str]) -> list[str]:
    """The instance that reads the raw number of one field."""
    if kind not in SHIFTS_OF_THREE_BYTES:
        return [f"      {name}:", f"        pos: {offset}", f"        type: {KAITAI_TYPES[kind]}"]
    lines = []
    byte_names = [_unique_helper(f"{name}_byte_{index}", taken) for index in range(kind_width(kind))]
    for index, byte_name in enumerate(byte_names):
        lines += [f"      {byte_name}:", f"        pos: {offset + index}", "        type: u1"]
    parts = [f"({byte_names[index]} << {shift})" for index, shift in enumerate(SHIFTS_OF_THREE_BYTES[kind])]
    return lines + [f"      {name}:", f"        value: {quoted(' | '.join(parts))}"]


def field_doc(field: dict[str, Any]) -> str:
    unit = field["unit"] or "not known"
    return (
        f"{field['name']}. Unit: {unit}. Formula: {field['formula']}. Confidence: {field['confidence']}. "
        f"Evidence: {field['evidence']}"
    )


def field_lines(column: DecodedColumn, doc: str, taken: set[str]) -> list[str]:
    """The instances of one field: its raw number and, when it has a formula, the converted value."""
    if column.factor == 1:
        return raw_lines(column.column, column.offset, column.kind, taken) + [f"        doc: {quoted(doc)}"]
    raw_name = _unique_helper(f"{column.column}_raw", taken)
    return raw_lines(raw_name, column.offset, column.kind, taken) + [
        f"      {column.column}:",
        f"        value: {quoted(f'{raw_name} * {column.factor!r}')}",
        f"        doc: {quoted(doc)}",
    ]


def type_lines(layout: TypeLayout, docs: dict[str, str]) -> list[str]:
    lines = [
        f"  {layout.label}:",
        f"    doc: {quoted(f'Payload of {layout.length} bytes. Offsets count from its first byte.')}",
        "    instances:",
    ]
    taken = {column.column for column in layout.columns}
    for column in layout.columns:
        lines += field_lines(column, docs[column.column], taken)
    return lines


def ksy_text(norad: int, satellite: str, layouts: list[TypeLayout], fields: list[dict[str, Any]]) -> str:
    """The whole decoder file. `fields` are the entries of fields.json."""
    docs = {field["columns"][0]: field_doc(field) for field in fields}
    about = (
        f"Decoder for the telemetry of {satellite} (NORAD {norad}), made by Orbital Rosetta from recorded "
        "messages. No documentation was consulted. The fields are hypotheses that the data supports. Only "
        "the satellite's team can confirm them. Reads one received message: the AX.25 radio header, then "
        f"the payload. A checksum after the payload is not read. Bytes without a field have no name. {DATA_CREDIT}"
    )
    lines = [
        "meta:",
        f"  id: {decoder_id(norad)}",
        f"  title: {quoted(f'{satellite} ({norad}) telemetry, fields identified by Orbital Rosetta')}",
        f"doc: {quoted(about)}",
        *HEADER_LINES,
        *payload_lines(layouts),
    ]
    for layout in layouts:
        lines += type_lines(layout, docs)
    return "\n".join(lines) + "\n"
