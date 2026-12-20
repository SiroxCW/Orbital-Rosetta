"""Whole-hour station clock offset detection and formatting."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import timedelta

from .io import FrameRow
from .propagate import (
    CompiledTle,
    StationGeometry,
    make_station_geometry,
    propagate_to_ecef,
    station_elevation_from_geometry,
)

MIN_ELEVATION_OK_DEG = -2.0
DEEP_BELOW_HORIZON_DEG = -8.0
SAME_PASS_GUARD_WINDOW = timedelta(minutes=20)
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
    min_elev_deg: float = MIN_ELEVATION_OK_DEG,
    station_geoms_by_observer: Mapping[str, StationGeometry] | None = None,
    epoch_timestamps: Sequence[float] | None = None,
) -> dict[str, int]:
    """Detect unambiguous whole-hour clock offsets for stations with bad frames."""
    epochs = epoch_timestamps if epoch_timestamps is not None else [t.epoch_ts for t in tles]
    shifts: dict[str, int] = {}
    for observer, bad_frames in bad_frames_by_observer.items():
        if len(bad_frames) < MIN_BAD_ROWS_FOR_CLOCK_FIX:
            continue
        geom = station_geoms_by_observer.get(observer) if station_geoms_by_observer is not None else None
        if geom is None:
            coords = station_coords_by_observer.get(observer)
            if coords is None:
                continue
            geom = make_station_geometry(coords[0], coords[1])

        if len(bad_frames) <= SAMPLE_LIMIT:
            sample = bad_frames
        else:
            sample = [
                bad_frames[(i * len(bad_frames)) // SAMPLE_LIMIT]
                for i in range(SAMPLE_LIMIT)
            ]

        n_sample = len(sample)
        min_relevant_hits = (MIN_HIT_RATE - MIN_MARGIN) * n_sample
        candidates: list[tuple[float, int]] = []
        for shift_h in CANDIDATE_HOUR_SHIFTS:
            delta = timedelta(hours=shift_h)
            hits = 0
            for sample_idx, frame in enumerate(sample):
                if hits + (n_sample - sample_idx) < min_relevant_hits:
                    break
                shifted_dt = frame.dt_utc + delta
                try:
                    _r_teme, _age, _jd, _fr, r_ecef = propagate_to_ecef(shifted_dt, tles, epochs)
                except ValueError:
                    continue
                if station_elevation_from_geometry(r_ecef, geom) >= min_elev_deg:
                    hits += 1
            hit_rate = hits / n_sample
            candidates.append((hit_rate, shift_h))

        candidates.sort(key=lambda item: (-item[0], abs(item[1]), item[1]))
        best_rate, best_h = candidates[0]
        second_best_rate = candidates[1][0]
        if best_rate >= MIN_HIT_RATE and (best_rate - second_best_rate) >= MIN_MARGIN:
            shifts[observer] = best_h

    return shifts
