"""Step 4, third test: values that count up at a steady rate, such as a clock or an uptime counter."""

from datetime import timedelta
from statistics import median

from backend.pipeline.candidates import Candidate, MessageType, neighbour_pairs, wide_candidate
from backend.pipeline.findings import Finding, Reading

DESCRIPTION = (
    "The value grows at a steady rate compared with the time of reception. That is a clock, an uptime "
    "counter or a message counter. `ticks_per_second` near 1 means seconds. `zero_point_utc` is the "
    "moment at which the value would have been 0. If it is the same for the whole recorded period "
    "(small `zero_point_spread_hours`, no resets), the value is a clock that counts from that moment. "
    "If the value fell back several times (`times_the_value_fell_back`), it is an uptime counter that "
    "restarts with the on-board computer. A rate that is not a round number per second and has no "
    "stable zero point may be a message counter. Use the unit only when the rate supports it."
)
MODULUS = 1 << 16
MIN_PAIRS = 30
MIN_STEADY_SHARE = 0.9
# Above this rate two bytes wrap around within a few minutes and a steady rate cannot be told from noise.
MAX_TICKS_PER_SECOND = 100.0
# Receive times have a resolution of one second, so a step may be off by the ticks of about a second.
SECONDS_OF_SLACK = 1.5
RELATIVE_SLACK = 0.05
MAX_LONG_GAP = timedelta(days=2)
MIN_WIDE_SHARE = 0.8


def seconds_between(message_type: MessageType, first: int, second: int) -> float:
    members = message_type.members
    return (members[second].message.frame_utc - members[first].message.frame_utc).total_seconds()


def steady_rate(message_type: MessageType, candidate: Candidate, pairs: list[int]) -> tuple[float, float] | None:
    """Ticks per second and the share of neighbouring messages that fit this rate. None: not steady."""
    unsigned = [value % MODULUS for value in candidate.values]
    steps = [
        ((unsigned[index + 1] - unsigned[index]) % MODULUS, seconds_between(message_type, index, index + 1))
        for index in pairs
    ]
    rate = median(step / seconds for step, seconds in steps)
    if not 0 < rate <= MAX_TICKS_PER_SECOND:
        return None
    fitting = sum(
        abs(step - rate * seconds) <= rate * (SECONDS_OF_SLACK + RELATIVE_SLACK * seconds) + 1
        for step, seconds in steps
    )
    share = fitting / len(steps)
    return (rate, share) if share >= MIN_STEADY_SHARE else None


def follows_receive_time(message_type: MessageType) -> bool:
    """Does the type hold a counter that grows in step with the receive time? Then its messages are live."""
    pairs = neighbour_pairs(message_type.members)
    if len(pairs) < MIN_PAIRS:
        return False
    return any(
        candidate.width == 2 and steady_rate(message_type, candidate, pairs) is not None
        for candidate in message_type.candidates
    )


def long_pairs(message_type: MessageType) -> list[int]:
    """Indexes i where member i + 1 was received later, but at most two days later."""
    members = message_type.members
    return [
        index
        for index in range(len(members) - 1)
        if timedelta(0) < members[index + 1].message.frame_utc - members[index].message.frame_utc <= MAX_LONG_GAP
    ]


def keeps_rate_over_long_gaps(message_type: MessageType, wide: Candidate, rate: float, pairs: list[int]) -> bool:
    """True when the wide reading also grows at this rate between messages that are hours apart.

    Two bytes alone cannot show this, because they wrap around in between.
    """
    if len(pairs) < MIN_PAIRS:
        return False
    fitting = 0
    for index in pairs:
        seconds = seconds_between(message_type, index, index + 1)
        step = wide.values[index + 1] - wide.values[index]
        fitting += abs(step - rate * seconds) <= rate * (SECONDS_OF_SLACK + RELATIVE_SLACK * seconds) + 1
    return fitting >= MIN_WIDE_SHARE * len(pairs)


def widest_reading(message_type: MessageType, low_word: Candidate, rate: float) -> Candidate:
    """The two bytes that count, extended to 4 or 3 bytes when the bytes next to them count along."""
    pairs = long_pairs(message_type)
    little = low_word.kind.endswith("LE")
    for width in (4, 3):
        offset = low_word.offset if little else low_word.end - width
        if offset < 0 or offset + width > message_type.length:
            continue
        wide = wide_candidate(message_type.members, offset, width, "little" if little else "big")
        upper_part_moves = len({value >> 16 for value in wide.values}) > 1
        if upper_part_moves and keeps_rate_over_long_gaps(message_type, wide, rate, pairs):
            return wide
    return low_word


def zero_point(message_type: MessageType, candidate: Candidate, rate: float) -> tuple[str, float]:
    """The moment at which the value would have been 0, and how far that moment spreads, in hours."""
    moments = sorted(
        parsed.message.frame_utc - timedelta(seconds=value / rate)
        for parsed, value in zip(message_type.members, candidate.values)
    )
    middle = moments[len(moments) // 2]
    spread = moments[int(0.9 * (len(moments) - 1))] - moments[int(0.1 * (len(moments) - 1))]
    return f"{middle:%Y-%m-%d %H:%M:%S}", round(spread.total_seconds() / 3600, 1)


def to_finding(message_type: MessageType, counter: Candidate, rate: float, share: float, pair_count: int) -> Finding:
    fell_back = sum(later < earlier for earlier, later in zip(counter.values, counter.values[1:]))
    measured = {"ticks_per_second": round(rate, 4), "share_of_neighbouring_messages_that_fit": round(share, 3)}
    evidence = (
        f"Grows by {rate:.4g} per second of receive time in {share:.0%} of {pair_count} pairs of messages "
        f"received within two minutes of each other."
    )
    if counter.width == 2:
        hours = MODULUS / rate / 3600
        measured |= {"bytes": 2, "starts_again_from_zero_every_hours": round(hours, 1)}
        evidence += (
            f" Only two bytes count, so the value starts again from 0 every {hours:.1f} hours and no zero "
            "point can be measured."
        )
    else:
        zero, spread = zero_point(message_type, counter, rate)
        measured |= {
            "zero_point_utc": zero,
            "zero_point_spread_hours": spread,
            "times_the_value_fell_back": fell_back,
        }
        evidence += (
            f" The {counter.width} bytes keep this rate between messages up to two days apart. Counting back at "
            f"this rate, the value was 0 around {zero} UTC (spread {spread:g} hours). It fell back {fell_back} times."
        )
    return Finding(
        test="clock",
        message_type=message_type,
        readings=[Reading("counter", counter, evidence)],
        measured=measured,
        # The reading with the finest steps wins against the coarser ones inside the same bytes.
        strength=share + rate / (10 * MAX_TICKS_PER_SECOND) + counter.width,
        # The steady growth is measured against receive times and nothing is fitted to it. The
        # unit rests on the same comparison, so it is not a second, independent piece of evidence.
        independent="partly",
    )


def clock_findings(message_type: MessageType) -> list[Finding]:
    """The readings of this type that count up at a steady rate."""
    pairs = neighbour_pairs(message_type.members)
    if len(pairs) < MIN_PAIRS:
        return []
    found: list[Finding] = []
    for candidate in message_type.candidates:
        if candidate.width != 2:
            continue
        steady = steady_rate(message_type, candidate, pairs)
        if steady is None:
            continue
        rate, share = steady
        counter = widest_reading(message_type, candidate, rate)
        found.append(to_finding(message_type, counter, rate, share, len(pairs)))
    kept: list[Finding] = []
    for finding in sorted(found, key=lambda finding: -finding.strength):
        if not any(finding.readings[0].candidate.overlaps(other.readings[0].candidate) for other in kept):
            kept.append(finding)
    return kept
