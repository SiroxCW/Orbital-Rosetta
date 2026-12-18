"""Whole-hour station clock offset detection and formatting."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import timedelta

from .io import FrameRow
from .propagate import (
    CompiledTle,
    datetime_to_jday,
    gmst_rad,
    propagate_frame,
    station_elevation_deg,
    teme_to_ecef,
)

MIN_BAD_ROWS_FOR_CLOCK_FIX = 5
SAMPLE_LIMIT = 100
MIN_HIT_RATE = 0.70
MIN_MARGIN = 0.15
CANDIDATE_HOUR_SHIFTS = tuple(h for h in range(-14, 15) if h != 0)


def format_shift_quality(shift_hours: int) -> str:
    """Format a non-zero whole-hour clock shift as a ``fixed_<shift>`` quality label."""
    if isinstance(shift_hours, bool) or not isinstance(shift_hours, int) or shift_hours == 0:
        raise ValueError(
            f"Clock shift must be a non-zero integer number of hours, got {shift_hours!r}"
        )
    return f"fixed_{shift_hours:+d}h"


def detect_station_clock_shifts(
    bad_frames_by_observer: Mapping[str, Sequence[FrameRow]],
    station_coords_by_observer: Mapping[str, tuple[float, float]],
    tles: list[CompiledTle],
    min_elev_deg: float = -2.0,
) -> dict[str, int]:
    """Detect unambiguous whole-hour clock offsets for stations with bad frames."""
    shifts: dict[str, int] = {}
    for observer, bad_frames in bad_frames_by_observer.items():
        if len(bad_frames) < MIN_BAD_ROWS_FOR_CLOCK_FIX:
            continue
        coords = station_coords_by_observer.get(observer)
        if coords is None:
            continue
        lat_deg, lon_deg = coords

        if len(bad_frames) <= SAMPLE_LIMIT:
            sample = bad_frames
        else:
            sample = [
                bad_frames[(i * len(bad_frames)) // SAMPLE_LIMIT]
                for i in range(SAMPLE_LIMIT)
            ]

        candidates: list[tuple[float, int]] = []
        for shift_h in CANDIDATE_HOUR_SHIFTS:
            delta = timedelta(hours=shift_h)
            hits = 0
            for frame in sample:
                shifted_dt = frame.dt_utc + delta
                r_teme, _ = propagate_frame(shifted_dt, tles)
                jd, fr = datetime_to_jday(shifted_dt)
                gmst = gmst_rad(jd, fr)
                r_ecef = teme_to_ecef(r_teme, gmst)
                elev = station_elevation_deg(r_ecef, lat_deg, lon_deg)
                if elev >= min_elev_deg:
                    hits += 1
            hit_rate = hits / len(sample)
            candidates.append((hit_rate, shift_h))

        candidates.sort(key=lambda item: (-item[0], abs(item[1]), item[1]))
        best_rate, best_h = candidates[0]
        second_best_rate = candidates[1][0]
        if best_rate >= MIN_HIT_RATE and (best_rate - second_best_rate) >= MIN_MARGIN:
            shifts[observer] = best_h

    return shifts
