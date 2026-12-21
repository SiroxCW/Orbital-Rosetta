"""Maidenhead grid locator parser for SatNOGS observer names."""

from __future__ import annotations


_PAIR_SPECS = (
    ("A", "R", 18),  # fields: 20 deg lon, 10 deg lat
    ("0", "9", 10),  # squares: 2 deg lon, 1 deg lat
    ("A", "X", 24),  # subsquares
    ("0", "9", 10),  # extended squares
    ("A", "X", 24),  # sub-subsquares
)


def parse_observer_locator(observer: str) -> tuple[float, float] | None:
    """Parse ``<name>-<locator>`` and return cell center ``(lat_deg, lon_deg)``.

    Supports 4-, 6-, 8-, and 10-character Maidenhead grid locators
    (case-insensitive) after the last ``-``. Returns ``None`` if no ``-`` is
    present or the suffix is not a valid Maidenhead locator.
    """
    if "-" not in observer:
        return None
    _, suffix = observer.rsplit("-", 1)
    # Reject non-ASCII before uppercasing so characters like "ß" cannot expand to 2 ASCII chars.
    if not suffix.isascii() or len(suffix) not in (4, 6, 8, 10):
        return None

    loc = suffix.upper()
    lon = -180.0
    lat = -90.0
    lon_step = 360.0
    lat_step = 180.0

    for pair_idx, (lo_char, hi_char, divisor) in enumerate(_PAIR_SPECS):
        pos = pair_idx * 2
        if pos >= len(loc):
            break
        lon_ch, lat_ch = loc[pos], loc[pos + 1]
        if not (lo_char <= lon_ch <= hi_char and lo_char <= lat_ch <= hi_char):
            return None
        base = ord(lo_char)
        lon_step /= divisor
        lat_step /= divisor
        lon += (ord(lon_ch) - base) * lon_step
        lat += (ord(lat_ch) - base) * lat_step

    return (lat + 0.5 * lat_step, lon + 0.5 * lon_step)
