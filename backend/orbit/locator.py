"""Maidenhead grid locator parser for SatNOGS observer names."""

from __future__ import annotations


def parse_observer_locator(observer: str) -> tuple[float, float] | None:
    """Parse ``<name>-<locator>`` and return cell center ``(lat_deg, lon_deg)``.

    Supports 4-, 6-, 8-, and 10-character Maidenhead grid locators
    (case-insensitive) after the last ``-``. Returns ``None`` if no ``-`` is
    present or the suffix is not a valid Maidenhead locator.
    """
    if "-" not in observer:
        return None
    _, suffix = observer.rsplit("-", 1)
    if len(suffix) not in (4, 6, 8, 10):
        return None

    loc = suffix.upper()

    # Pair 1: fields A..R (20 deg lon, 10 deg lat)
    lon_f, lat_f = loc[0], loc[1]
    if not ("A" <= lon_f <= "R" and "A" <= lat_f <= "R"):
        return None
    lon = -180.0 + (ord(lon_f) - ord("A")) * 20.0
    lat = -90.0 + (ord(lat_f) - ord("A")) * 10.0

    # Pair 2: squares 0..9 (2 deg lon, 1 deg lat)
    lon_s, lat_s = loc[2], loc[3]
    if not ("0" <= lon_s <= "9" and "0" <= lat_s <= "9"):
        return None
    lon_step = 2.0
    lat_step = 1.0
    lon += (ord(lon_s) - ord("0")) * lon_step
    lat += (ord(lat_s) - ord("0")) * lat_step

    # Pair 3 (optional): subsquares a..x (2/24 deg lon, 1/24 deg lat)
    if len(loc) >= 6:
        lon_ss, lat_ss = loc[4], loc[5]
        if not ("A" <= lon_ss <= "X" and "A" <= lat_ss <= "X"):
            return None
        lon_step /= 24.0
        lat_step /= 24.0
        lon += (ord(lon_ss) - ord("A")) * lon_step
        lat += (ord(lat_ss) - ord("A")) * lat_step

    # Pair 4 (optional): extended squares 0..9 (2/240 deg lon, 1/240 deg lat)
    if len(loc) >= 8:
        lon_es, lat_es = loc[6], loc[7]
        if not ("0" <= lon_es <= "9" and "0" <= lat_es <= "9"):
            return None
        lon_step /= 10.0
        lat_step /= 10.0
        lon += (ord(lon_es) - ord("0")) * lon_step
        lat += (ord(lat_es) - ord("0")) * lat_step

    # Pair 5 (optional): sub-subsquares a..x (2/5760 deg lon, 1/5760 deg lat)
    if len(loc) == 10:
        lon_sss, lat_sss = loc[8], loc[9]
        if not ("A" <= lon_sss <= "X" and "A" <= lat_sss <= "X"):
            return None
        lon_step /= 24.0
        lat_step /= 24.0
        lon += (ord(lon_sss) - ord("A")) * lon_step
        lat += (ord(lat_sss) - ord("A")) * lat_step

    return (lat + 0.5 * lat_step, lon + 0.5 * lon_step)
