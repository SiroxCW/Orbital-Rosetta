"""Step 4, first test: values that add up, such as battery cells and the pack voltage."""

from itertools import combinations

from backend.pipeline.candidates import Candidate, MessageType
from backend.pipeline.findings import Finding, Reading

DESCRIPTION = (
    "Two values in the same message add up to a third value in almost every message. In satellite "
    "telemetry that is a set of parts and their total, for example battery cells and the pack voltage, "
    "or the currents of several solar panels and their sum."
)
MIN_DISTINCT = 8
# Counts of difference that rounding on board may cause.
TOLERANCE = 2
MIN_SHARE = 0.98
SAMPLE_SIZE = 12
# A sum that holds in 98% of all messages may still miss in a sampled one.
ALLOWED_SAMPLE_MISSES = 2
# Each part must move at least this much of the total's range. Otherwise
# "a + b = c" only says that a and c are copies and b is about zero.
MIN_PART_SPAN_SHARE = 0.05


def family(candidate: Candidate) -> str:
    """Width and byte order. Only readings of the same family are added up."""
    return candidate.kind[1:]


def sample_indexes(count: int) -> list[int]:
    step = max(1, count // SAMPLE_SIZE)
    return list(range(0, count, step))[:SAMPLE_SIZE]


def mostly_adds_up(part_1: list[int], part_2: list[int], total: list[int]) -> bool:
    misses = 0
    for a, b, c in zip(part_1, part_2, total):
        if abs(a + b - c) > TOLERANCE:
            misses += 1
            if misses > ALLOWED_SAMPLE_MISSES:
                return False
    return True


def share_adding_up(part_1: Candidate, part_2: Candidate, total: Candidate) -> float:
    hits = sum(abs(a + b - c) <= TOLERANCE for a, b, c in zip(part_1.values, part_2.values, total.values))
    return hits / len(total.values)


def both_parts_matter(part_1: Candidate, part_2: Candidate, total: Candidate) -> bool:
    least = MIN_PART_SPAN_SHARE * (total.high - total.low)
    return total.high > total.low and part_1.high - part_1.low >= least and part_2.high - part_2.low >= least


def to_finding(message_type: MessageType, part_1: Candidate, part_2: Candidate, total: Candidate, share: float) -> Finding:
    count = len(message_type.members)
    told = f"in {share:.1%} of {count} messages (a difference of up to {TOLERANCE} counts is allowed)"
    return Finding(
        test="sum",
        message_type=message_type,
        readings=[
            Reading(
                "part 1",
                part_1,
                f"Together with the value at offset {part_2.offset} it adds up to the value at offset {total.offset} {told}.",
            ),
            Reading(
                "part 2",
                part_2,
                f"Together with the value at offset {part_1.offset} it adds up to the value at offset {total.offset} {told}.",
            ),
            Reading(
                "total",
                total,
                f"Equals the sum of the values at offset {part_1.offset} and {part_2.offset} {told}.",
            ),
        ],
        measured={"share_of_messages_where_the_parts_add_up": round(share, 4)},
        strength=share,
        independent="yes",
    )


def sums_in_family(message_type: MessageType, members: list[Candidate]) -> list[Finding]:
    indexes = sample_indexes(len(message_type.members))
    samples = {id(candidate): [candidate.values[index] for index in indexes] for candidate in members}
    found = []
    for part_1, part_2 in combinations(members, 2):
        if part_1.overlaps(part_2):
            continue
        for total in members:
            if total is part_1 or total is part_2 or total.overlaps(part_1) or total.overlaps(part_2):
                continue
            # The few sampled messages sort out nearly every triple before all messages are compared.
            if not mostly_adds_up(samples[id(part_1)], samples[id(part_2)], samples[id(total)]):
                continue
            share = share_adding_up(part_1, part_2, total)
            if share >= MIN_SHARE and both_parts_matter(part_1, part_2, total):
                found.append(to_finding(message_type, part_1, part_2, total, share))
    return found


def sum_findings(message_type: MessageType) -> list[Finding]:
    """Every pair of readings that adds up to a third one in nearly all messages of this type."""
    by_family: dict[str, list[Candidate]] = {}
    for candidate in message_type.candidates:
        if candidate.distinct >= MIN_DISTINCT:
            by_family.setdefault(family(candidate), []).append(candidate)
    return [finding for members in by_family.values() for finding in sums_in_family(message_type, members)]
