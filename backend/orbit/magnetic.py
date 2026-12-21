"""Offline IGRF geomagnetic field evaluation using ppigrf."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime, timezone

import numpy as np
import ppigrf


_IGRF_MIN_DT = datetime(1900, 1, 1, 12, 0, 0)
_IGRF_MAX_DT = datetime(2030, 1, 1, 0, 0, 0)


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

    lons_all = np.asarray(lons_deg, dtype=np.float64)
    lats_all = np.asarray(lats_deg, dtype=np.float64)
    # ppigrf expects altitude >= 0 km above the reference ellipsoid.
    alts_all = np.maximum(np.asarray(alts_km, dtype=np.float64), 0.0)
    results_arr = np.empty(n, dtype=np.float64)

    for (year, month, day), indices in groups.items():
        # Clamp to ppigrf's covered coefficient window so corrupt `bad` timestamps
        # (< 1900 or >= 2030) neither crash with NaN nor emit stdout warnings.
        raw_dt = datetime(year, month, day, 12, 0, 0)
        day_dt = min(max(raw_dt, _IGRF_MIN_DT), _IGRF_MAX_DT)
        idx_arr = np.asarray(indices, dtype=np.intp)

        be, bn, bu = ppigrf.igrf(lons_all[idx_arr], lats_all[idx_arr], alts_all[idx_arr], day_dt)
        totals = np.sqrt(be[0] ** 2 + bn[0] ** 2 + bu[0] ** 2)
        if not np.all(np.isfinite(totals)):
            raise ValueError(f"IGRF produced non-finite magnetic field on {year:04d}-{month:02d}-{day:02d}")
        results_arr[idx_arr] = totals

    return results_arr.tolist()
