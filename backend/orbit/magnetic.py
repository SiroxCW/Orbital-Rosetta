"""Offline IGRF geomagnetic field evaluation using ppigrf."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime, timezone

import numpy as np
import ppigrf


def compute_mag_expected_nt(
    lats_deg: Sequence[float],
    lons_deg: Sequence[float],
    alts_km: Sequence[float],
    dates_utc: Sequence[datetime],
) -> list[float]:
    """Compute total IGRF magnetic field intensity (nT) batched by UTC calendar day."""
    n = len(lats_deg)
    if not (len(lons_deg) == n and len(alts_km) == n and len(dates_utc) == n):
        raise ValueError(
            "Input sequences lats_deg, lons_deg, alts_km, and dates_utc must have equal length"
        )
    if n == 0:
        return []

    groups: dict[tuple[int, int, int], list[int]] = defaultdict(list)
    for idx, dt in enumerate(dates_utc):
        if dt.tzinfo is None:
            raise ValueError(f"Expected timezone-aware UTC datetime at index {idx}, got {dt!r}")
        utc = dt.astimezone(timezone.utc)
        groups[(utc.year, utc.month, utc.day)].append(idx)

    results = [0.0] * n
    for (year, month, day), indices in groups.items():
        # ppigrf requires naive datetime; midday avoids extra evaluations per day
        day_dt = datetime(year, month, day, 12, 0, 0)
        lons_arr = np.array([lons_deg[i] for i in indices], dtype=np.float64)
        lats_arr = np.array([lats_deg[i] for i in indices], dtype=np.float64)
        # ppigrf expects altitude >= 0 km above the reference ellipsoid.
        alts_arr = np.array([max(alts_km[i], 0.0) for i in indices], dtype=np.float64)

        be, bn, bu = ppigrf.igrf(lons_arr, lats_arr, alts_arr, day_dt)
        totals = np.sqrt(be[0] ** 2 + bn[0] ** 2 + bu[0] ** 2)
        if not np.all(np.isfinite(totals)):
            raise ValueError(f"IGRF produced non-finite magnetic field on {year:04d}-{month:02d}-{day:02d}")
        for idx, val in zip(indices, totals.tolist(), strict=True):
            results[idx] = val

    return results
