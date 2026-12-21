"""Step 4, first test: values that add up, such as battery cells and the pack voltage.

The parts are 2 to 8 values of the same type that follow each other without a
gap. The total may sit anywhere else in the message.
"""

from backend.pipeline.candidates import Candidate, MessageType
from backend.pipeline.findings import Finding, Reading

DESCRIPTION = (
    "Several neighbouring values of the same type add up to another value of the same message, in "
    "almost every message. In satellite telemetry that is a set of parts and their total, for example "
    "battery cells and the pack voltage, or the currents of several solar panels and their sum. "
    "`number_of_parts` and the ranges of the raw numbers help to tell these apart."
)
MIN_DISTINCT = 8
MIN_PARTS = 2
MAX_PARTS = 8
MIN_SHARE = 0.98
SAMPLE_SIZE = 12
# A sum that holds in 98% of all messages may still miss in a sampled one.
ALLOWED_SAMPLE_MISSES = 2
# Each part must move at least this much of the total's range. Otherwise
# "a + b = c" only says that a and c are copies and b is about zero.
MIN_PART_SPAN_SHARE = 0.05


def tolerance(parts: int) -> int:
    """Counts of difference that rounding on board may cause: half a count for each part, and one more."""
    return max(2, parts // 2 + 1)


def family(candidate: Candidate) -> str:
    """Width and byte order. Only readings of the same family are added up."""
    return candidate.kind[1:]


def sample_indexes(count: int) -> list[int]:
    step = max(1, count // SAMPLE_SIZE)
    return list(range(0, count, step))[:SAMPLE_SIZE]


def mostly_equal(sums: list[int], total: list[int], allowed: int) -> bool:
    misses = 0
    for added, whole in zip(sums, total):
        if abs(added - whole) > allowed:
            misses += 1
            if misses > ALLOWED_SAMPLE_MISSES:
                return False
    return True


def share_equal(sums: list[int], total: list[int], allowed: int) -> float:
    return sum(abs(added - whole) <= allowed for added, whole in zip(sums, total)) / len(total)


def all_parts_matter(parts: list[Candidate], total: Candidate) -> bool:
    least = MIN_PART_SPAN_SHARE * (total.high - total.low)
    return total.high > total.low and all(part.high - part.low >= least for part in parts)


def neighbour_runs(members: list[Candidate]) -> list[list[Candidate]]:
    """Every run of 2 to 8 readings of one family that follow each other without a gap."""
    by_offset = {candidate.offset: candidate for candidate in members}
    runs = []
    for first in members:
        run = [first]
        while len(run) < MAX_PARTS and run[-1].end in by_offset:
            run.append(by_offset[run[-1].end])
            if len(run) >= MIN_PARTS:
                runs.append(list(run))
    return runs


def can_hold_the_total(total: Candidate, part: Candidate) -> bool:
    """A total is at least as wide as its parts and has their byte order. One byte has no byte order."""
    if total.width < part.width:
        return False
    return part.width == 1 or total.width == 1 or total.kind[-2:] == part.kind[-2:]


def listed(offsets: list[int]) -> str:
    if len(offsets) == 1:
        return str(offsets[0])
    return f"{', '.join(str(offset) for offset in offsets[:-1])} and {offsets[-1]}"


def part_evidence(part: Candidate, offsets: list[int], total: Candidate, told: str) -> str:
    others = [offset for offset in offsets if offset != part.offset]
    values = "value" if len(others) == 1 else "values"
    return f"Together with the {values} at offset {listed(others)} it adds up to the value at offset {total.offset} {told}."


def to_finding(message_type: MessageType, parts: list[Candidate], total: Candidate, share: float) -> Finding:
    allowed = tolerance(len(parts))
    told = f"in {share:.1%} of {len(message_type.members)} messages (a difference of up to {allowed} counts is allowed)"
    offsets = [part.offset for part in parts]
    readings = [
        Reading(f"part {number}", part, part_evidence(part, offsets, total, told))
        for number, part in enumerate(parts, start=1)
    ]
    readings.append(Reading("total", total, f"Equals the sum of the values at offset {listed(offsets)} {told}."))
    return Finding(
        test="sum",
        message_type=message_type,
        readings=readings,
        measured={"share_of_messages_where_the_parts_add_up": round(share, 4), "number_of_parts": len(parts)},
        strength=share,
        independent="yes",
    )


def sums_in_family(message_type: MessageType, members: list[Candidate], totals: list[Candidate]) -> list[Finding]:
    indexes = sample_indexes(len(message_type.members))
    eligible_totals = [
        (total, [total.values[index] for index in indexes])
        for total in totals
        if can_hold_the_total(total, members[0])
    ]
    found = []
    for parts in neighbour_runs(members):
        span_start, span_end = parts[0].offset, parts[-1].end
        allowed = tolerance(len(parts))
        sampled_sums = [sum(part.values[index] for part in parts) for index in indexes]
        sums: list[int] | None = None
        for total, sampled_total in eligible_totals:
            if total.offset < span_end and span_start < total.end:
                continue
            # The few sampled messages sort out nearly every total before all messages are compared.
            if not mostly_equal(sampled_sums, sampled_total, allowed):
                continue
            if sums is None:
                sums = [sum(values) for values in zip(*(part.values for part in parts))]
            share = share_equal(sums, total.values, allowed)
            if share >= MIN_SHARE and all_parts_matter(parts, total):
                found.append(to_finding(message_type, parts, total, share))
    return found


def sum_findings(message_type: MessageType) -> list[Finding]:
    """Every run of neighbouring readings that adds up to another reading in nearly all messages of this type."""
    usable = [candidate for candidate in message_type.candidates if candidate.distinct >= MIN_DISTINCT]
    by_family: dict[str, list[Candidate]] = {}
    for candidate in usable:
        by_family.setdefault(family(candidate), []).append(candidate)
    return [finding for members in by_family.values() for finding in sums_in_family(message_type, members, usable)]
