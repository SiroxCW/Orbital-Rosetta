"""Step 3: where values may start and end inside one type of message.

Nothing is decided here. Every offset is read in several ways (one byte, two
bytes in both byte orders) and each reading is measured. The physics tests of
step 4 run on these readings, and only a reading that passes a test becomes a
field.
"""

from dataclasses import dataclass
from datetime import timedelta

from backend.pipeline.framing import Parsed

# Two messages count as neighbours in time when they are at most this far apart.
NEIGHBOUR_GAP = timedelta(seconds=120)
MIN_NEIGHBOUR_PAIRS = 30
# When one byte order is this much rougher than the other, it is dropped.
BYTE_ORDER_FACTOR = 2.0
# (name of the reading, width in bytes, byte order)
READINGS = (("u8", 1, "little"), ("u16 LE", 2, "little"), ("u16 BE", 2, "big"))


@dataclass(frozen=True)
class Candidate:
    """One way to read the bytes at one offset, with its value in every message of the type."""

    offset: int
    kind: str
    width: int
    values: list[int]
    distinct: int
    low: int
    high: int
    # Mean step between neighbouring messages divided by the span of the
    # value. Near 0 is smooth, about 0.33 is noise. None: too few neighbours.
    roughness: float | None

    @property
    def end(self) -> int:
        return self.offset + self.width

    def overlaps(self, other: "Candidate") -> bool:
        return self.offset < other.end and other.offset < self.end


@dataclass(frozen=True)
class MessageType:
    label: str
    length: int
    # Without duplicates, oldest first.
    members: list[Parsed]
    candidates: list[Candidate]


def percentile(ordered: list[int], share: float) -> int:
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


def span(values: list[int]) -> tuple[int, int]:
    """The 1st and the 99th percentile, so that a few broken messages do not set the range."""
    ordered = sorted(values)
    return percentile(ordered, 0.01), percentile(ordered, 0.99)


def as_signed(values: list[int], width: int) -> list[int]:
    half, full = 1 << (8 * width - 1), 1 << (8 * width)
    return [value - full if value >= half else value for value in values]


def best_sign(values: list[int], width: int) -> tuple[list[int], bool, int, int]:
    """Reads the values as signed when that makes their range at least twice as narrow."""
    ordered = sorted(values)
    low, high = percentile(ordered, 0.01), percentile(ordered, 0.99)
    half = 1 << (8 * width - 1)
    # Constant or never sets the sign bit: signed interpretation is identical.
    if ordered[0] == ordered[-1] or ordered[-1] < half:
        return values, False, low, high
    signed = as_signed(values, width)
    signed_ordered = sorted(signed)
    signed_low, signed_high = percentile(signed_ordered, 0.01), percentile(signed_ordered, 0.99)
    if 2 * (signed_high - signed_low) <= high - low:
        return signed, True, signed_low, signed_high
    return values, False, low, high


def neighbour_pairs(members: list[Parsed], max_gap: timedelta = NEIGHBOUR_GAP) -> list[tuple[int, int]]:
    """Adjacent trusted index pairs (i, j) received within `max_gap` of each other."""
    trusted = [index for index, parsed in enumerate(members) if parsed.message.time_trusted]
    return [
        (first, second)
        for first, second in zip(trusted, trusted[1:])
        if timedelta(0) < members[second].message.frame_utc - members[first].message.frame_utc <= max_gap
    ]


def roughness(values: list[int], pairs: list[tuple[int, int]], low: int, high: int) -> float | None:
    if len(pairs) < MIN_NEIGHBOUR_PAIRS:
        return None
    if high == low:
        return 0.0
    mean_step = sum(abs(values[second] - values[first]) for first, second in pairs) / len(pairs)
    return round(mean_step / (high - low), 4)


def read_candidate(
    members: list[Parsed], pairs: list[tuple[int, int]], offset: int, reading: tuple[str, int, str]
) -> Candidate:
    name, width, byte_order = reading
    if width == 1:
        unsigned = [parsed.payload[offset] for parsed in members]
    else:
        unsigned = [int.from_bytes(parsed.payload[offset : offset + width], byte_order) for parsed in members]
    values, signed, low, high = best_sign(unsigned, width)
    distinct = len(set(values))
    return Candidate(
        offset=offset,
        kind=name.replace("u", "i", 1) if signed else name,
        width=width,
        values=values,
        distinct=distinct,
        low=low,
        high=high,
        roughness=0.0 if distinct == 1 else roughness(values, pairs, low, high),
    )


def drop_worse_byte_order(little: Candidate, big: Candidate) -> list[Candidate]:
    if little.roughness is None or big.roughness is None:
        return [little, big]
    if little.roughness > BYTE_ORDER_FACTOR * big.roughness:
        return [big]
    if big.roughness > BYTE_ORDER_FACTOR * little.roughness:
        return [little]
    return [little, big]


def find_candidates(members: list[Parsed], length: int) -> list[Candidate]:
    """Every reading of every offset whose value is not the same in all messages."""
    pairs = neighbour_pairs(members)
    found: list[Candidate] = []
    for offset in range(length):
        one_byte = read_candidate(members, pairs, offset, READINGS[0])
        if one_byte.distinct > 1:
            found.append(one_byte)
        if offset + 2 <= length:
            little = read_candidate(members, pairs, offset, READINGS[1])
            big = read_candidate(members, pairs, offset, READINGS[2])
            if little.distinct > 1:
                found += drop_worse_byte_order(little, big)
    return found


def build_type(label: str, members: list[Parsed]) -> MessageType:
    ordered = sorted(members, key=lambda parsed: (parsed.message.frame_utc, parsed.message.row))
    length = len(ordered[0].payload)
    return MessageType(label=label, length=length, members=ordered, candidates=find_candidates(ordered, length))


def kind_width(kind: str) -> int:
    """Bytes of a reading named like `u8`, `i16 LE` or `u32 BE`."""
    return int(kind[1:].split()[0]) // 8


def decode(payload: bytes, offset: int, kind: str) -> int:
    """The raw value of one reading in one payload."""
    byte_order = "big" if kind.endswith("BE") else "little"
    return int.from_bytes(payload[offset : offset + kind_width(kind)], byte_order, signed=kind.startswith("i"))


def wide_candidate(members: list[Parsed], offset: int, width: int, byte_order: str) -> Candidate:
    """An unsigned reading of 3 or 4 bytes, for counters that outgrow two bytes."""
    name = f"u{8 * width} {'BE' if byte_order == 'big' else 'LE'}"
    values = [int.from_bytes(parsed.payload[offset : offset + width], byte_order) for parsed in members]
    low, high = span(values)
    return Candidate(
        offset=offset,
        kind=name,
        width=width,
        values=values,
        distinct=len(set(values)),
        low=low,
        high=high,
        roughness=roughness(values, neighbour_pairs(members), low, high),
    )
