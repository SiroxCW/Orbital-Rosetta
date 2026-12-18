"""Step 4, second test: values that follow sunlight and shadow.

The lighting comes from the orbit calculation, so it is independent of the
bytes. Only messages with a checked receive time count, and duplicates are
left out. A message type that holds stored records fails this test by itself,
because old records have nothing to do with the lighting at reception.
"""

from bisect import bisect_left, bisect_right
from datetime import timedelta
from statistics import median

from backend.pipeline.candidates import Candidate, MessageType
from backend.pipeline.findings import Finding, Reading

DESCRIPTION = (
    "The value differs between messages received while the satellite was in sunlight and in Earth's "
    "shadow. Known patterns: high in sunlight and near zero in shadow is a solar panel current or "
    "power. A few percent lower in shadow than in sunlight is a battery or bus voltage. A value that "
    "is only somewhat higher in sunlight may be a temperature or a light sensor. Higher in shadow "
    "can be a heater or a battery discharge current. `share_of_shadow_values_near_zero` and the two "
    "medians tell these apart. If they do not, say so in the note and lower the confidence."
)
MIN_DISTINCT = 8
MIN_PER_LIGHTING = 30
# Share of (sunlit, shadow) pairs in which the sunlit value is the higher one. 0.5 means no difference.
STRONG_SHARE = 0.8
# A counter or a slow drift looks like a lighting effect when the shadow passes come late in the
# recorded period. So the test also needs brackets: a shadow pass between two sunlit passes. A real
# lighting effect sets the shadow pass apart from both. A value that only grows lies between them.
MIN_BRACKETS = 5
MIN_BRACKETS_AGREEING = 0.8
MIN_PER_PASS = 3
MAX_GAP_IN_PASS = timedelta(minutes=30)
MAX_BRACKET_SPAN = timedelta(days=3)
NEAR_ZERO_SHARE_OF_RANGE = 0.02
MAX_FINDINGS_PER_TYPE = 12

# Member indexes of a sunlit pass, the shadow pass after it and the sunlit pass after that.
Bracket = tuple[list[int], list[int], list[int]]


def share_higher(values: list[int], others: list[int]) -> float:
    """Share of pairs (value, other) in which the value is higher. Equal pairs count half."""
    ordered = sorted(others)
    wins = sum((bisect_left(ordered, value) + bisect_right(ordered, value)) / 2 for value in values)
    return wins / (len(values) * len(ordered))


def lighting_indexes(message_type: MessageType) -> tuple[list[int], list[int]]:
    """Indexes of the members received in sunlight and in shadow, with a checked receive time."""
    sunlit, eclipse = [], []
    for index, parsed in enumerate(message_type.members):
        if not parsed.message.time_trusted:
            continue
        if parsed.message.illumination == "sunlit":
            sunlit.append(index)
        elif parsed.message.illumination == "eclipse":
            eclipse.append(index)
    return sunlit, eclipse


def passes(message_type: MessageType, sunlit: list[int], eclipse: list[int]) -> list[tuple[bool, list[int]]]:
    """Runs of members with the same lighting and no long gap: (is in sunlight, member indexes)."""
    in_sun = set(sunlit)
    runs: list[tuple[bool, list[int]]] = []
    for index in sorted(sunlit + eclipse):
        lit = index in in_sun
        if runs and runs[-1][0] == lit and time_between(message_type, runs[-1][1][-1], index) <= MAX_GAP_IN_PASS:
            runs[-1][1].append(index)
        else:
            runs.append((lit, [index]))
    return [run for run in runs if len(run[1]) >= MIN_PER_PASS]


def time_between(message_type: MessageType, first: int, second: int) -> timedelta:
    return message_type.members[second].message.frame_utc - message_type.members[first].message.frame_utc


def brackets(message_type: MessageType, sunlit: list[int], eclipse: list[int]) -> list[Bracket]:
    """Every shadow pass that has a sunlit pass shortly before and shortly after it."""
    runs = passes(message_type, sunlit, eclipse)
    found = []
    for (lit_before, before), (lit, shadow), (lit_after, after) in zip(runs, runs[1:], runs[2:]):
        close = time_between(message_type, before[-1], after[0]) <= MAX_BRACKET_SPAN
        if lit_before and not lit and lit_after and close:
            found.append((before, shadow, after))
    return found


def brackets_agreeing(candidate: Candidate, found: list[Bracket], sunlit_is_higher: bool) -> int:
    """In how many brackets the shadow pass differs from both sunlit passes in the expected direction."""
    agreeing = 0
    for before, shadow, after in found:
        in_shadow = median(candidate.values[index] for index in shadow)
        differences = [median(candidate.values[index] for index in lit) - in_shadow for lit in (before, after)]
        agreeing += all(difference > 0 if sunlit_is_higher else difference < 0 for difference in differences)
    return agreeing


def near_zero_share(values: list[int], candidate: Candidate) -> float:
    limit = NEAR_ZERO_SHARE_OF_RANGE * max(abs(candidate.low), abs(candidate.high))
    return sum(abs(value) <= limit for value in values) / len(values)


def lighting_finding(
    message_type: MessageType,
    candidate: Candidate,
    sunlit: list[int],
    eclipse: list[int],
    found: list[Bracket],
) -> Finding | None:
    in_sun = [candidate.values[index] for index in sunlit]
    in_shadow = [candidate.values[index] for index in eclipse]
    share = share_higher(in_sun, in_shadow)
    if 1 - STRONG_SHARE < share < STRONG_SHARE:
        return None
    agreeing = brackets_agreeing(candidate, found, sunlit_is_higher=share >= STRONG_SHARE)
    if agreeing < MIN_BRACKETS_AGREEING * len(found):
        return None
    median_sun, median_shadow = median(in_sun), median(in_shadow)
    evidence = (
        f"Median {median_sun:g} in sunlight and {median_shadow:g} in shadow, over {len(in_sun)} and "
        f"{len(in_shadow)} messages with a checked receive time. The sunlit value is the higher one in "
        f"{share:.0%} of all pairs of one sunlit and one shadow message. In {agreeing} of the {len(found)} "
        f"cases where a shadow pass lies between two sunlit passes, it differs from both in that direction."
    )
    return Finding(
        test="sunlight",
        message_type=message_type,
        readings=[Reading("value", candidate, evidence)],
        measured={
            "median_in_sunlight": median_sun,
            "median_in_shadow": median_shadow,
            "share_of_pairs_where_sunlit_is_higher": round(share, 3),
            "share_of_shadow_values_near_zero": round(near_zero_share(in_shadow, candidate), 3),
            "share_of_sunlit_values_near_zero": round(near_zero_share(in_sun, candidate), 3),
            "shadow_passes_between_two_sunlit_passes": len(found),
            "of_those_differing_from_both_in_the_same_direction": agreeing,
            "roughness": candidate.roughness,
        },
        # A wider reading wins a tie against the single byte inside it.
        strength=abs(share - 0.5) * 2 + 0.001 * candidate.width,
        independent="yes",
    )


def sunlight_findings(message_type: MessageType) -> list[Finding]:
    """The readings of this type that differ clearly and consistently between sunlight and shadow."""
    sunlit, eclipse = lighting_indexes(message_type)
    if len(sunlit) < MIN_PER_LIGHTING or len(eclipse) < MIN_PER_LIGHTING:
        return []
    between = brackets(message_type, sunlit, eclipse)
    if len(between) < MIN_BRACKETS:
        return []
    found = []
    for candidate in message_type.candidates:
        if candidate.distinct < MIN_DISTINCT:
            continue
        finding = lighting_finding(message_type, candidate, sunlit, eclipse, between)
        if finding is not None:
            found.append(finding)
    return strongest_without_overlap(found)[:MAX_FINDINGS_PER_TYPE]


def strongest_without_overlap(findings: list[Finding]) -> list[Finding]:
    """One finding per group of bytes: the same bytes pass as one byte and as two bytes in both orders."""
    kept: list[Finding] = []
    for finding in sorted(findings, key=lambda finding: -finding.strength):
        candidate = finding.readings[0].candidate
        if not any(candidate.overlaps(other.readings[0].candidate) for other in kept):
            kept.append(finding)
    return kept
