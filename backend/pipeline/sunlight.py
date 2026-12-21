"""Step 4, second test: values that follow sunlight and shadow.

The lighting comes from the orbit calculation, so it is independent of the
bytes. Only messages with a checked receive time count, and duplicates are
left out.

The test is meant for live messages. A type counts as live when it holds a
counter that follows the receive time. Without such a counter nothing shows
whether the messages are live or stored records, so the findings of that
type say so and never get more than low confidence. Stored records also fail
the test by themselves, because old records have nothing to do with the
lighting at reception.

Two patterns pass. Order: the value is higher in one lighting than in the
other, which includes a value that is zero in shadow. Fixed number: the value
holds one number in one lighting and other numbers in the other. That is a
value that is missing in shadow, and it also catches signed values that swing
to both sides of zero in sunlight.
"""

from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
from statistics import median
from typing import Any

from backend.pipeline.candidates import Candidate, MessageType
from backend.pipeline.clocks import follows_receive_time
from backend.pipeline.findings import Finding, Reading, strongest_without_overlap

DESCRIPTION = (
    "The value differs between messages received while the satellite was in sunlight and in Earth's "
    "shadow. `messages_in_sunlight` and `messages_in_shadow` say how many messages each side had. "
    "`in_shadow_the_value_is` says what the value does in shadow: `zero`, `missing` (it holds one fixed "
    "number there instead of a reading; that number is a placeholder and not a measurement) or "
    "`a changing reading`. Known patterns: high in sunlight and zero in shadow is a solar panel current "
    "or power. A reading that changes in sunlight and is missing in shadow comes from a part that only "
    "works while it is lit, such as a solar panel or a sensor that looks at the Sun. A few percent lower "
    "in shadow than in sunlight is a battery or bus voltage. A signed value that is below zero in one "
    "lighting and not in the other (`share_of_shadow_values_below_zero`, "
    "`share_of_sunlit_values_below_zero`) is a flow that changes its direction with the lighting, such as "
    "the current into and out of a battery. A value that is only somewhat higher in sunlight may be a "
    "temperature or a light sensor. Higher in shadow can be a heater or a discharge current. A value with "
    "only a few distinct numbers in both lightings is a state or a flag and not a measurement. If the "
    "measurements fit none of these, or more than one, give the general name and say in the note what is "
    "open. `messages_shown_to_be_live` false means that the messages may be stored records: then use "
    "low confidence."
)
MIN_DISTINCT = 8
MIN_PER_LIGHTING = 30
# Share of (sunlit, shadow) pairs in which the sunlit value is the higher one. 0.5 means no difference.
STRONG_SHARE = 0.8
# Share of the messages in one lighting that hold the same number, while at most the rest of the
# share does in the other lighting.
FIXED_SHARE = 0.9
# A counter or a slow drift looks like a lighting effect when the shadow passes come late in the
# recorded period. So the test also needs brackets: a pass in one lighting between two passes in the
# other. A real lighting effect sets the middle pass apart from both. A value that only grows lies
# between them.
MIN_BRACKETS = 4
MIN_BRACKETS_AGREEING = 0.8
MIN_PER_PASS = 3
MAX_GAP_IN_PASS = timedelta(minutes=30)
MAX_BRACKET_SPAN = timedelta(days=3)
NEAR_ZERO_SHARE_OF_RANGE = 0.02
MAX_FINDINGS_PER_TYPE = 16
# Among readings that pass equally well, the smoother one wins. This sets the reading that starts
# at the right byte apart from the one that starts in the middle of a value.
ROUGHNESS_WEIGHT = 0.1
UNKNOWN_ROUGHNESS = 0.33
BRACKET_WORDS = "cases where a pass in one lighting lies between two passes in the other"


@dataclass(frozen=True)
class Bracket:
    """Member indexes of three passes that follow each other. The middle one has the other lighting."""

    before: list[int]
    middle: list[int]
    after: list[int]
    middle_in_shadow: bool


@dataclass(frozen=True)
class Lighting:
    """What the test has to work with in one type of message."""

    sunlit: list[int]
    eclipse: list[int]
    brackets: list[Bracket]
    live: bool

    @property
    def enough_messages(self) -> bool:
        return min(len(self.sunlit), len(self.eclipse)) >= MIN_PER_LIGHTING

    @property
    def enough_brackets(self) -> bool:
        return len(self.brackets) >= MIN_BRACKETS


@dataclass(frozen=True)
class Pattern:
    """One way in which a reading follows the lighting, as measured."""

    strength: float
    sentence: str
    measured: dict[str, Any]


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
    """Every pass that has a pass in the other lighting shortly before and shortly after it."""
    runs = passes(message_type, sunlit, eclipse)
    found = []
    for (lit_before, before), (lit, middle), (lit_after, after) in zip(runs, runs[1:], runs[2:]):
        close = time_between(message_type, before[-1], after[0]) <= MAX_BRACKET_SPAN
        if lit_before != lit and lit_after != lit and close:
            found.append(Bracket(before, middle, after, middle_in_shadow=not lit))
    return found


def values_at(candidate: Candidate, indexes: list[int]) -> list[int]:
    return [candidate.values[index] for index in indexes]


def order_agrees(
    bracket: Bracket, sunlit_is_higher: bool, medians: dict[tuple[int, ...], float]
) -> bool:
    """Does the middle pass differ from both outer passes in the expected direction?"""
    in_middle = medians[tuple(bracket.middle)]
    above = [in_middle - medians[tuple(outer)] for outer in (bracket.before, bracket.after)]
    middle_is_higher = sunlit_is_higher != bracket.middle_in_shadow
    return all(difference > 0 if middle_is_higher else difference < 0 for difference in above)


def order_pattern(candidate: Candidate, in_sun: list[int], in_shadow: list[int], found: list[Bracket]) -> Pattern | None:
    """The value is the higher one in sunlight, or in shadow, in most pairs and in most brackets."""
    share = share_higher(in_sun, in_shadow)
    if 1 - STRONG_SHARE < share < STRONG_SHARE:
        return None
    medians = {
        key: median(values_at(candidate, indexes))
        for bracket in found
        for indexes in (bracket.before, bracket.middle, bracket.after)
        for key in (tuple(indexes),)
    }
    agreeing = sum(order_agrees(bracket, share >= STRONG_SHARE, medians) for bracket in found)
    if agreeing < MIN_BRACKETS_AGREEING * len(found):
        return None
    return Pattern(
        strength=abs(share - 0.5) * 2,
        sentence=(
            f"The sunlit value is the higher one in {share:.0%} of all pairs of one sunlit and one shadow "
            f"message. In {agreeing} of the {len(found)} {BRACKET_WORDS}, the middle pass differs from both "
            f"in that direction."
        ),
        measured={
            "share_of_pairs_where_sunlit_is_higher": round(share, 3),
            "passes_between_two_passes_in_the_other_lighting": len(found),
            "of_those_differing_from_both_in_the_same_direction": agreeing,
        },
    )


def mostly(values: list[int], number: int) -> bool:
    return 2 * values.count(number) > len(values)


def fixed_agrees(
    bracket: Bracket, fixed_in_shadow: bool, flags: dict[tuple[int, ...], bool]
) -> bool:
    """Do only the passes in the fixed lighting hold the number?"""
    middle_is_fixed = bracket.middle_in_shadow == fixed_in_shadow
    outer = (bracket.before, bracket.after)
    return flags[tuple(bracket.middle)] == middle_is_fixed and all(
        flags[tuple(indexes)] != middle_is_fixed for indexes in outer
    )


def fixed_pattern(candidate: Candidate, in_sun: list[int], in_shadow: list[int], found: list[Bracket]) -> Pattern | None:
    """The value holds one number in one lighting and other numbers in the other."""
    for there, elsewhere, fixed_in_shadow in ((in_shadow, in_sun, True), (in_sun, in_shadow, False)):
        number, count = Counter(there).most_common(1)[0]
        share_there, share_elsewhere = count / len(there), elsewhere.count(number) / len(elsewhere)
        if share_there < FIXED_SHARE or share_elsewhere > 1 - FIXED_SHARE:
            continue
        flags = {
            key: mostly(values_at(candidate, indexes), number)
            for bracket in found
            for indexes in (bracket.before, bracket.middle, bracket.after)
            for key in (tuple(indexes),)
        }
        agreeing = sum(fixed_agrees(bracket, fixed_in_shadow, flags) for bracket in found)
        if agreeing < MIN_BRACKETS_AGREEING * len(found):
            continue
        fixed, changing = ("shadow", "sunlit") if fixed_in_shadow else ("sunlit", "shadow")
        return Pattern(
            strength=share_there - share_elsewhere,
            sentence=(
                f"The value is exactly {number} in {share_there:.0%} of the {fixed} messages and in "
                f"{share_elsewhere:.0%} of the {changing} messages. In {agreeing} of the {len(found)} "
                f"{BRACKET_WORDS}, only the {fixed} passes hold that number."
            ),
            measured={
                "fixed_number": number,
                "fixed_in": "shadow" if fixed_in_shadow else "sunlight",
                "share_of_messages_with_the_fixed_number_in_that_lighting": round(share_there, 3),
                "share_of_messages_with_the_fixed_number_in_the_other_lighting": round(share_elsewhere, 3),
                "passes_between_two_passes_in_the_other_lighting": len(found),
                "of_those_where_only_the_fixed_lighting_holds_the_number": agreeing,
            },
        )
    return None


def near_zero_share(values: list[int], candidate: Candidate) -> float:
    limit = NEAR_ZERO_SHARE_OF_RANGE * max(abs(candidate.low), abs(candidate.high))
    return sum(abs(value) <= limit for value in values) / len(values)


def smoothness_penalty(candidate: Candidate) -> float:
    rough = UNKNOWN_ROUGHNESS if candidate.roughness is None else candidate.roughness
    return ROUGHNESS_WEIGHT * rough


def below_zero_share(values: list[int]) -> float:
    return round(sum(value < 0 for value in values) / len(values), 3)


def in_shadow_the_value_is(in_shadow: list[int], candidate: Candidate, patterns: list[Pattern]) -> str:
    """Zero, missing or a changing reading. A value that holds one fixed number in shadow has no reading there."""
    fixed = [pattern.measured["fixed_number"] for pattern in patterns if pattern.measured.get("fixed_in") == "shadow"]
    if fixed and fixed[0] != 0:
        return f"missing (it holds the fixed number {fixed[0]})"
    if fixed or near_zero_share(in_shadow, candidate) >= FIXED_SHARE:
        return "zero"
    return "a changing reading"


def live_sentence(live: bool) -> str:
    if live:
        return "The type holds a counter that follows the receive time, so its messages are live."
    return "The type holds no counter that follows the receive time, so it is not shown that its messages are live."


def lighting_finding(message_type: MessageType, candidate: Candidate, lighting: Lighting) -> Finding | None:
    in_sun, in_shadow = values_at(candidate, lighting.sunlit), values_at(candidate, lighting.eclipse)
    found = lighting.brackets
    tried = (order_pattern(candidate, in_sun, in_shadow, found), fixed_pattern(candidate, in_sun, in_shadow, found))
    patterns = [pattern for pattern in tried if pattern is not None]
    if not patterns:
        return None
    median_sun, median_shadow = median(in_sun), median(in_shadow)
    shadow_value = in_shadow_the_value_is(in_shadow, candidate, patterns)
    evidence = (
        f"Median {median_sun:g} in sunlight and {median_shadow:g} in shadow, over {len(in_sun)} and "
        f"{len(in_shadow)} messages with a checked receive time. In shadow the value is {shadow_value}. "
    ) + " ".join([*(pattern.sentence for pattern in patterns), live_sentence(lighting.live)])
    measured: dict[str, Any] = {
        "messages_in_sunlight": len(in_sun),
        "messages_in_shadow": len(in_shadow),
        "messages_shown_to_be_live": lighting.live,
        "in_shadow_the_value_is": shadow_value,
        "median_in_sunlight": median_sun,
        "median_in_shadow": median_shadow,
        "distinct_values_in_sunlight": len(set(in_sun)),
        "distinct_values_in_shadow": len(set(in_shadow)),
        "share_of_shadow_values_near_zero": round(near_zero_share(in_shadow, candidate), 3),
        "share_of_sunlit_values_near_zero": round(near_zero_share(in_sun, candidate), 3),
        "roughness": candidate.roughness,
    }
    if candidate.kind.startswith("i"):
        measured |= {
            "share_of_shadow_values_below_zero": below_zero_share(in_shadow),
            "share_of_sunlit_values_below_zero": below_zero_share(in_sun),
        }
    for pattern in patterns:
        measured |= pattern.measured
    return Finding(
        test="sunlight",
        message_type=message_type,
        readings=[Reading("value", candidate, evidence)],
        measured=measured,
        # A wider reading wins a tie against the single byte inside it.
        strength=max(pattern.strength for pattern in patterns) + 0.001 * candidate.width - smoothness_penalty(candidate),
        independent="yes",
        # The lighting shows that the value depends on the Sun. What it measures stays a reading
        # of the pattern, so a name from this test alone is never certain. In messages that may be
        # stored records, the lighting at reception may not be the lighting of the measurement.
        confidence_limit="medium" if lighting.live else "low",
    )


def lighting_of(message_type: MessageType) -> Lighting:
    sunlit, eclipse = lighting_indexes(message_type)
    return Lighting(sunlit, eclipse, brackets(message_type, sunlit, eclipse), follows_receive_time(message_type))


def format_lighting_note(message_type: MessageType, lighting: Lighting, passed: int) -> str:
    """For the log: how many messages each lighting had in this type, and why it was tested or not."""
    counted = (
        f"Type {message_type.label}: {len(lighting.sunlit)} messages in sunlight and {len(lighting.eclipse)} in "
        f"shadow with a checked receive time. Passes that lie between two passes in the other lighting: "
        f"{len(lighting.brackets)}."
    )
    if not lighting.enough_messages:
        return f"{counted} Not tested: each lighting needs at least {MIN_PER_LIGHTING} messages."
    if not lighting.enough_brackets:
        return (
            f"{counted} Not tested: at least {MIN_BRACKETS} such passes are needed to tell an effect of the "
            f"lighting from a value that drifts."
        )
    return f"{counted} {live_sentence(lighting.live)} Tested: {passed} readings follow the lighting."


def lighting_note(message_type: MessageType, passed: int) -> str:
    """For the log: how many messages each lighting had in this type, and why it was tested or not."""
    return format_lighting_note(message_type, lighting_of(message_type), passed)


def sunlight_findings_with_note(message_type: MessageType) -> tuple[list[Finding], str]:
    """Findings and log note computed from a single lighting analysis pass."""
    lighting = lighting_of(message_type)
    if not (lighting.enough_messages and lighting.enough_brackets):
        return [], format_lighting_note(message_type, lighting, 0)
    found = []
    for candidate in message_type.candidates:
        if candidate.distinct < MIN_DISTINCT:
            continue
        finding = lighting_finding(message_type, candidate, lighting)
        if finding is not None:
            found.append(finding)
    kept = strongest_without_overlap(found)[:MAX_FINDINGS_PER_TYPE]
    return kept, format_lighting_note(message_type, lighting, len(kept))


def sunlight_findings(message_type: MessageType) -> list[Finding]:
    """The readings of this type that differ clearly and consistently between sunlight and shadow."""
    kept, _note = sunlight_findings_with_note(message_type)
    return kept
