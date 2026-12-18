"""Offline IGRF geomagnetic field evaluation using ppigrf."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime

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
        groups[(dt.year, dt.month, dt.day)].append(idx)

    results = [0.0] * n
    for (year, month, day), indices in groups.items():
        # ppigrf requires naive datetime; midday avoids extra evaluations per day
        day_dt = datetime(year, month, day, 12, 0, 0)
        lons_arr = np.array([lons_deg[i] for i in indices], dtype=np.float64)
        lats_arr = np.array([lats_deg[i] for i in indices], dtype=np.float64)
        alts_arr = np.array([max(alts_km[i], 0.0) for i in indices], dtype=np.float64)

        be, bn, bu = ppigrf.igrf(lons_arr, lats_arr, alts_arr, day_dt)
        totals = np.sqrt(be[0] ** 2 + bn[0] ** 2 + bu[0] ** 2)

        for idx, mag_nt in zip(indices, totals, strict=True):
            val = float(mag_nt)
            if not math.isfinite(val):
                raise ValueError(f"IGRF produced non-finite magnetic field at index {idx}")
            results[idx] = val

    return results
