"""Step 3: separates the kinds of message a satellite sends.

Code groups by payload length and finds bytes near the start that take only
a few values. Whether such a byte is a type marker (it selects the layout of
the rest) or just a value is a judgment, so the model decides it.

A message without an AX.25 radio header has nothing to remove, so the whole
message is its payload. Such messages are grouped by length in the same way,
but in groups of their own, apart from the messages with a header.
"""

import json
from collections import Counter
from dataclasses import dataclass
from typing import Any

from backend.pipeline.framing import Parsed
from backend.pipeline.model import Model

MARKER_SEARCH_BYTES = 8
MARKER_MAX_VALUES = 6
# A value of a possible marker counts when at least this share of the group has it.
MARKER_MIN_SHARE = 0.03
# Groups below this size are labelled but not analysed: too few messages for statistics.
MIN_GROUP_SIZE = 200
SAMPLES_PER_VALUE = 2
SAMPLE_BYTES = 28
# Start of the labels of binary messages: with a radio header, and without one.
HEADED_PREFIX = "len"
HEADERLESS_PREFIX = "noheader_len"
HEADED_GROUPING = "They were grouped by payload length (the bytes after the\nradio header)."
HEADERLESS_GROUPING = (
    "These messages have no radio header, so the whole message is the\npayload. They were grouped by its length."
)

QUESTION = """\
A satellite sends several kinds of message. {grouping} In each group, the listed offsets near the start of the payload take only a few
values. Decide for each group which of these offsets are type markers: bytes that select how the
rest of the payload is laid out, such as a message type.
A byte that is just a value with few states (a flag, a mode, the high byte of a number, a sign
extension 00/FF) is not a marker. If the samples of two values show the same layout, it is not a
marker. When unsure, leave it out.

Groups:
{groups}

Answer with this JSON object:
{{"groups": [{{"length": <payload length>, "marker_offsets": [<offsets, may be empty>],
              "reason": "one plain sentence"}}]}}
"""


@dataclass(frozen=True)
class LengthGroup:
    """All binary messages of one payload length, either with or without a radio header."""

    length: int
    members: list[Parsed]
    # offset -> how often each value occurs there, for offsets that may be type markers
    marker_candidates: dict[int, dict[int, int]]
    # What code alone calls this group, for example `len70`.
    label: str
    has_header: bool


def base_label(parsed: Parsed) -> str:
    """The type of a message as far as code alone can tell."""
    if parsed.is_text:
        return "text" if parsed.header else "text_no_header"
    return f"{HEADED_PREFIX if parsed.header else HEADERLESS_PREFIX}{len(parsed.payload)}"


def is_binary_label(label: str) -> bool:
    """True for the label of a binary message, which is grouped by its length."""
    return label.startswith((HEADED_PREFIX, HEADERLESS_PREFIX))


def has_no_header(label: str) -> bool:
    return label.startswith(HEADERLESS_PREFIX)


def group_words(label: str) -> str:
    """The label of a length group in words, for the log and the report."""
    if has_no_header(label):
        return f"Message length {label.removeprefix(HEADERLESS_PREFIX)} B without a radio header"
    return f"Payload length {label.removeprefix(HEADED_PREFIX)} B"


def marker_candidates(members: list[Parsed]) -> dict[int, dict[int, int]]:
    payloads = sorted({parsed.payload for parsed in members})
    found = {}
    for offset in range(min(MARKER_SEARCH_BYTES, len(payloads[0]))):
        counts = Counter(payload[offset] for payload in payloads)
        frequent = [value for value, count in counts.items() if count >= MARKER_MIN_SHARE * len(payloads)]
        if 2 <= len(counts) <= MARKER_MAX_VALUES and len(frequent) >= 2:
            found[offset] = dict(sorted(counts.items()))
    return found


def length_groups(parsed_messages: list[Parsed]) -> list[LengthGroup]:
    """The groups large enough to analyse, largest first."""
    by_label: dict[str, list[Parsed]] = {}
    for parsed in parsed_messages:
        label = base_label(parsed)
        if is_binary_label(label) and not parsed.duplicate:
            by_label.setdefault(label, []).append(parsed)
    groups = [
        LengthGroup(len(members[0].payload), members, marker_candidates(members), label, bool(members[0].header))
        for label, members in by_label.items()
        if members[0].payload and len(members) >= MIN_GROUP_SIZE
    ]
    return sorted(groups, key=lambda group: -len(group.members))


def samples(group: LengthGroup, offset: int) -> dict[str, list[str]]:
    """A few payload starts for every value of a possible marker, as hex."""
    shown: dict[str, list[str]] = {}
    for parsed in group.members:
        examples = shown.setdefault(str(parsed.payload[offset]), [])
        if len(examples) < SAMPLES_PER_VALUE:
            examples.append(parsed.payload[:SAMPLE_BYTES].hex())
    return shown


def describe(group: LengthGroup) -> dict[str, Any]:
    return {
        "length": group.length,
        "messages": len(group.members),
        "possible_markers": [
            {"offset": offset, "value_counts": counts, "samples_by_value": samples(group, offset)}
            for offset, counts in group.marker_candidates.items()
        ],
    }


def checked_markers(data: dict[str, Any], groups: list[LengthGroup]) -> dict[int, tuple[list[int], str]] | None:
    """Length -> (marker offsets, reason), or None when the answer does not have the agreed form."""
    answers = data.get("groups")
    if not isinstance(answers, list) or (groups and not answers):
        return None
    allowed = {group.length: set(group.marker_candidates) for group in groups}
    markers: dict[int, tuple[list[int], str]] = {}
    for answer in answers:
        if not isinstance(answer, dict):
            return None
        length = answer.get("length")
        if type(length) is not int or length not in allowed:
            return None
        offsets, reason = answer.get("marker_offsets"), answer.get("reason")
        if not isinstance(offsets, list) or not all(type(o) is int and o in allowed[length] for o in offsets):
            return None
        if not isinstance(reason, str):
            return None
        markers[length] = (sorted(set(offsets)), " ".join(reason.split()))
    return markers


def ask_about_markers(
    asked: list[LengthGroup], grouping: str, model: Model, instructions: str
) -> dict[int, tuple[list[int], str]] | None:
    question = QUESTION.format(grouping=grouping, groups=json.dumps([describe(group) for group in asked], indent=1))
    for _ in range(2):
        markers = checked_markers(model.ask(instructions, question).data, asked)
        if markers is not None:
            return markers
    return None


def judge_markers(
    groups: list[LengthGroup], model: Model, instructions: str
) -> dict[str, tuple[list[int], str]] | None:
    """Asks the model which candidate offsets are type markers. None when it gave no usable answer.

    Returns group label -> (marker offsets, reason). Groups with and without a radio header are
    asked about apart, because the same length can occur in both.
    """
    judged: dict[str, tuple[list[int], str]] = {}
    for has_header, grouping in ((True, HEADED_GROUPING), (False, HEADERLESS_GROUPING)):
        asked = [group for group in groups if group.marker_candidates and group.has_header == has_header]
        if not asked:
            continue
        markers = ask_about_markers(asked, grouping, model, instructions)
        if markers is None:
            return None
        judged |= {group.label: markers[group.length] for group in asked if group.length in markers}
    return judged


def type_labels(parsed_messages: list[Parsed], markers: dict[str, list[int]]) -> list[str]:
    """The frame_type of every message: its length group plus the values of that group's markers.

    `markers` holds, for the label of a length group, the offsets of its marker bytes.
    """
    labels = []
    for parsed in parsed_messages:
        label = base_label(parsed)
        offsets = markers.get(label, [])
        labels.append(label + "".join(f"_{parsed.payload[offset]:02x}" for offset in offsets))
    return labels
