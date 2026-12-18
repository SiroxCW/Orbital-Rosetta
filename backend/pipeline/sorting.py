"""Step 3 as a whole: parts of each message, duplicates, message types, value candidates."""

from collections import Counter
from dataclasses import dataclass

from backend.pipeline.candidates import MessageType, build_type
from backend.pipeline.framing import Parsed, parse_all
from backend.pipeline.inputs import Message
from backend.pipeline.message_types import (
    MIN_GROUP_SIZE,
    group_words,
    has_no_header,
    is_binary_label,
    judge_markers,
    length_groups,
    type_labels,
)
from backend.pipeline.model import Model
from backend.pipeline.outputs import Log, StatusWriter

# Only the largest types are analysed, so that a run stays within minutes.
MAX_ANALYSED_TYPES = 10
SMOOTH_ROUGHNESS = 0.1


@dataclass(frozen=True)
class Sorted:
    parsed: list[Parsed]
    # The frame_type of every message, in the order of `parsed`.
    labels: list[str]
    types: list[MessageType]
    layout_notes: list[str]
    # Label of a length group, such as `len70` -> offsets of the bytes that mark the message type.
    markers: dict[str, list[int]]


def framing_notes(parsed: list[Parsed]) -> list[str]:
    header_lengths = Counter(len(item.header) for item in parsed if item.header)
    with_checksum = sum(item.had_checksum for item in parsed)
    duplicates = sum(item.duplicate for item in parsed)
    text_without_header = sum(item.is_text and not item.header for item in parsed)
    binary_without_header = sum(not item.is_text and not item.header for item in parsed)
    notes = []
    for length, count in header_lengths.most_common():
        notes.append(f"{count} of {len(parsed)} messages start with an AX.25 radio header of {length} bytes")
    if not header_lengths:
        notes.append("No AX.25 radio header was found")
    if with_checksum:
        notes.append(
            f"{with_checksum} messages ended with a 2-byte checksum that verified (CRC-16/X.25). It was removed"
        )
    notes.append(f"{duplicates} messages are duplicates: the same payload was received in the 30 seconds before")
    if text_without_header:
        notes.append(f"{text_without_header} messages are plain text without a radio header. They are not analysed")
    if binary_without_header:
        notes.append(
            f"{binary_without_header} messages are binary and have no radio header. For them the whole message "
            "is taken as the payload, and they are grouped by their length apart from the messages with a header"
        )
    return notes


def group_order(label: str) -> tuple[bool, int]:
    """Groups with a radio header first, then by length."""
    return has_no_header(label), int(label.rpartition("len")[2])


def choose_markers(parsed: list[Parsed], model: Model, instructions: str, log: Log) -> dict[str, list[int]]:
    """Label of a length group -> offsets of the bytes that mark the message type."""
    groups = length_groups(parsed)
    judged = judge_markers(groups, model, instructions)
    if judged is None:
        log.note("The model gave no usable answer about type markers. Messages are separated by length only.")
        return {}
    for label in sorted(judged, key=group_order):
        offsets, reason = judged[label]
        chosen = f"offsets {offsets} mark the message type" if offsets else "no type marker"
        log.note(f"{group_words(label)}: {chosen}. Reason given by model {model.name}: {reason}")
    return {label: offsets for label, (offsets, _) in judged.items() if offsets}


def build_types(parsed: list[Parsed], labels: list[str]) -> list[MessageType]:
    members: dict[str, list[Parsed]] = {}
    for item, label in zip(parsed, labels):
        if is_binary_label(label) and not item.duplicate and item.payload:
            members.setdefault(label, []).append(item)
    large = [(label, group) for label, group in members.items() if len(group) >= MIN_GROUP_SIZE]
    largest = sorted(large, key=lambda pair: -len(pair[1]))[:MAX_ANALYSED_TYPES]
    return [build_type(label, group) for label, group in largest]


def type_notes(types: list[MessageType], markers: dict[str, list[int]], labels: list[str]) -> list[str]:
    notes = [
        f"{group_words(label)}: the bytes at offset {markers[label]} select the message type. "
        "Their values are the hex endings of the type name"
        for label in sorted(markers, key=group_order)
    ]
    for message_type in types:
        where = (
            "is the whole message, which has no radio header"
            if has_no_header(message_type.label)
            else "starts after the radio header"
        )
        notes.append(
            f"Type {message_type.label}: {len(message_type.members)} messages without duplicates, "
            f"payload of {message_type.length} bytes, {where}"
        )
    analysed = {message_type.label for message_type in types}
    others = sum(is_binary_label(label) and label not in analysed for label in labels)
    if others:
        notes.append(f"{others} messages belong to types with too few messages to analyse")
    return notes


def sort_messages(messages: list[Message], model: Model, instructions: str, status: StatusWriter, log: Log) -> Sorted:
    status.running(3, "Removing radio headers and checksums and marking duplicates.")
    log.step(3)
    parsed = parse_all(messages)
    notes = framing_notes(parsed)
    for note in notes:
        log.note(f"{note}.")
    status.running(3, f"Model {model.name} is judging which bytes mark the type of a message.")
    markers = choose_markers(parsed, model, instructions, log)
    labels = type_labels(parsed, markers)
    status.running(3, "Finding where values start and end in each type of message.")
    types = build_types(parsed, labels)
    for message_type in types:
        smooth = sum(
            candidate.roughness is not None and candidate.roughness < SMOOTH_ROUGHNESS
            for candidate in message_type.candidates
        )
        log.note(
            f"Type {message_type.label}: {len(message_type.members)} messages, "
            f"{len(message_type.candidates)} possible readings of its bytes, {smooth} of them change smoothly."
        )
    if not types:
        log.note(f"No message type has {MIN_GROUP_SIZE} or more messages. Nothing can be analysed.")
    layout_notes = notes + type_notes(types, markers, labels)
    return Sorted(parsed=parsed, labels=labels, types=types, layout_notes=layout_notes, markers=markers)
