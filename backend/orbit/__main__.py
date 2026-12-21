"""Orbit calculations: the command ``python -m backend.orbit <norad>``."""

from __future__ import annotations

import sys
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from .clock import (
    DEEP_BELOW_HORIZON_DEG,
    MIN_BAD_ROWS_FOR_CLOCK_FIX,
    MIN_ELEVATION_OK_DEG,
    SAME_PASS_GUARD_WINDOW,
    detect_station_clock_shifts,
    format_shift_quality,
)
from .io import (
    FrameRow,
    OrbitContextRow,
    read_frames,
    read_tle_history,
    resolve_data_dir,
    write_orbit_context,
)
from .locator import parse_observer_locator
from .magnetic import compute_mag_expected_nt
from .propagate import (
    CompiledTle,
    StationGeometry,
    classify_illumination,
    compile_tles,
    ecef_to_geodetic_wgs84,
    make_station_geometry,
    propagate_to_ecef,
    station_elevation_from_geometry,
    sun_position_eci_km,
)


@dataclass(slots=True)
class _FrameEval:
    frame_utc: str
    dt_utc: datetime
    lat_deg: float
    lon_deg: float
    alt_km: float
    illum: str
    elev_deg: float | None
    tle_age_days: float
    quality: str


def _surface_and_illumination(
    r_teme: tuple[float, float, float],
    r_ecef: tuple[float, float, float],
    jd: float,
    fr: float,
) -> tuple[float, float, float, str]:
    """Compute WGS84 geodetic coordinates and shadow classification."""
    lat_deg, lon_deg, alt_km = ecef_to_geodetic_wgs84(r_ecef)
    r_sun = sun_position_eci_km(jd, fr)
    illum = classify_illumination(r_teme, r_sun)
    return lat_deg, lon_deg, alt_km, illum


def _near_any_ok_timestamp(dt_utc: datetime, sorted_ok_dts: list[datetime]) -> bool:
    if not sorted_ok_dts:
        return False
    pos = bisect_left(sorted_ok_dts, dt_utc)
    if pos < len(sorted_ok_dts) and sorted_ok_dts[pos] - dt_utc <= SAME_PASS_GUARD_WINDOW:
        return True
    if pos > 0 and dt_utc - sorted_ok_dts[pos - 1] <= SAME_PASS_GUARD_WINDOW:
        return True
    return False


def _evaluate_frames_initial(
    frames: list[FrameRow],
    compiled_tles: list[CompiledTle],
    epoch_timestamps: list[float],
) -> tuple[
    list[_FrameEval],
    dict[str, list[int]],
    dict[str, tuple[float, float]],
    dict[str, StationGeometry],
]:
    evals: list[_FrameEval] = []
    raw_bad_indices: dict[str, list[int]] = defaultdict(list)
    ok_dts_by_observer: dict[str, list[datetime]] = defaultdict(list)
    station_coords_by_observer: dict[str, tuple[float, float]] = {}
    station_geoms_cache: dict[str, StationGeometry | None] = {}
    station_geoms_by_observer: dict[str, StationGeometry] = {}
    state_by_dt: dict[
        datetime, tuple[float, tuple[float, float, float], float, float, float, str]
    ] = {}

    for idx, frame in enumerate(frames):
        cached_state = state_by_dt.get(frame.dt_utc)
        if cached_state is None:
            r_teme, tle_age_days, jd, fr, r_ecef = propagate_to_ecef(
                frame.dt_utc, compiled_tles, epoch_timestamps
            )
            lat_deg, lon_deg, alt_km, illum = _surface_and_illumination(
                r_teme, r_ecef, jd, fr
            )
            cached_state = (tle_age_days, r_ecef, lat_deg, lon_deg, alt_km, illum)
            state_by_dt[frame.dt_utc] = cached_state
        else:
            tle_age_days, r_ecef, lat_deg, lon_deg, alt_km, illum = cached_state

        if frame.observer not in station_geoms_cache:
            coords = parse_observer_locator(frame.observer)
            if coords is None:
                station_geoms_cache[frame.observer] = None
            else:
                station_coords_by_observer[frame.observer] = coords
                geom = make_station_geometry(coords[0], coords[1])
                station_geoms_cache[frame.observer] = geom
                station_geoms_by_observer[frame.observer] = geom

        geom = station_geoms_cache[frame.observer]
        if geom is None:
            elev_deg: float | None = None
            quality = "unchecked"
        else:
            elev_deg = station_elevation_from_geometry(r_ecef, geom)
            if elev_deg >= MIN_ELEVATION_OK_DEG:
                quality = "ok"
                ok_dts_by_observer[frame.observer].append(frame.dt_utc)
            else:
                quality = "bad"
                raw_bad_indices[frame.observer].append(idx)

        evals.append(
            _FrameEval(
                frame_utc=frame.export_utc,
                dt_utc=frame.dt_utc,
                lat_deg=lat_deg,
                lon_deg=lon_deg,
                alt_km=alt_km,
                illum=illum,
                elev_deg=elev_deg,
                tle_age_days=tle_age_days,
                quality=quality,
            )
        )

    # Filter out horizon-grazing AOS/LOS tails adjacent to verified `ok` passes,
    # and only nominate stations that have enough deep-below-horizon bad rows.
    bad_indices_by_observer: dict[str, list[int]] = {}
    for observer, indices in raw_bad_indices.items():
        sorted_ok = sorted(ok_dts_by_observer.get(observer, ()))
        eligible = [
            idx for idx in indices if not _near_any_ok_timestamp(frames[idx].dt_utc, sorted_ok)
        ]
        deep_count = sum(
            1
            for idx in eligible
            if evals[idx].elev_deg is not None and evals[idx].elev_deg < DEEP_BELOW_HORIZON_DEG
        )
        if deep_count >= MIN_BAD_ROWS_FOR_CLOCK_FIX:
            bad_indices_by_observer[observer] = eligible

    return evals, bad_indices_by_observer, station_coords_by_observer, station_geoms_by_observer


def _apply_clock_corrections(
    frames: list[FrameRow],
    evals: list[_FrameEval],
    bad_indices_by_observer: dict[str, list[int]],
    station_coords_by_observer: dict[str, tuple[float, float]],
    station_geoms_by_observer: dict[str, StationGeometry],
    compiled_tles: list[CompiledTle],
    epoch_timestamps: list[float],
) -> None:
    bad_frames_by_observer = {
        observer: [frames[idx] for idx in indices]
        for observer, indices in bad_indices_by_observer.items()
    }
    clock_shifts = detect_station_clock_shifts(
        bad_frames_by_observer,
        station_coords_by_observer,
        compiled_tles,
        min_elev_deg=MIN_ELEVATION_OK_DEG,
        station_geoms_by_observer=station_geoms_by_observer,
        epoch_timestamps=epoch_timestamps,
    )

    for observer, shift_h in clock_shifts.items():
        geom = station_geoms_by_observer[observer]
        fixed_label = format_shift_quality(shift_h)
        shift_delta = timedelta(hours=shift_h)
        for idx in bad_indices_by_observer[observer]:
            corrected_dt = frames[idx].dt_utc + shift_delta
            try:
                r_teme, tle_age_days, jd, fr, r_ecef = propagate_to_ecef(
                    corrected_dt, compiled_tles, epoch_timestamps
                )
            except ValueError:
                continue
            elev_deg = station_elevation_from_geometry(r_ecef, geom)
            if elev_deg < MIN_ELEVATION_OK_DEG:
                continue

            lat_deg, lon_deg, alt_km, illum = _surface_and_illumination(
                r_teme, r_ecef, jd, fr
            )
            ev = evals[idx]
            ev.frame_utc = corrected_dt.strftime("%Y-%m-%d %H:%M:%S")
            ev.dt_utc = corrected_dt
            ev.lat_deg = lat_deg
            ev.lon_deg = lon_deg
            ev.alt_km = alt_km
            ev.illum = illum
            ev.elev_deg = elev_deg
            ev.tle_age_days = tle_age_days
            ev.quality = fixed_label


def run_orbit(norad: int, data_dir: Path | None = None) -> Path:
    """Compute ``orbit_context.csv`` for ``norad`` and return the written path."""
    if isinstance(norad, bool) or not isinstance(norad, int) or norad <= 0:
        raise ValueError(f"NORAD ID must be a positive integer, got {norad!r}")

    base_dir = data_dir if data_dir is not None else resolve_data_dir()
    sat_dir = base_dir / str(norad)
    frames = read_frames(sat_dir / "frames.csv")
    tle_records = read_tle_history(sat_dir / "tle_history.json")
    compiled_tles = compile_tles(tle_records)
    epoch_timestamps = [tle.epoch_ts for tle in compiled_tles]

    # Pass 1: evaluate every frame at its delivered export_utc timestamp.
    evals, bad_indices_by_observer, station_coords_by_observer, station_geoms_by_observer = (
        _evaluate_frames_initial(frames, compiled_tles, epoch_timestamps)
    )

    # Pass 2: detect whole-hour station clock offsets and re-evaluate only bad rows.
    _apply_clock_corrections(
        frames,
        evals,
        bad_indices_by_observer,
        station_coords_by_observer,
        station_geoms_by_observer,
        compiled_tles,
        epoch_timestamps,
    )

    # Pass 3: compute IGRF magnetic field after clock corrections are finalized.
    mag_values = compute_mag_expected_nt(
        [ev.lat_deg for ev in evals],
        [ev.lon_deg for ev in evals],
        [ev.alt_km for ev in evals],
        [ev.dt_utc for ev in evals],
    )

    output_rows = [
        OrbitContextRow(
            row=frame.row,
            export_utc=frame.export_utc,
            observer=frame.observer,
            frame_utc=ev.frame_utc,
            rx_illum=ev.illum,
            rx_lat=ev.lat_deg,
            rx_lon=ev.lon_deg,
            rx_alt_km=ev.alt_km,
            mag_expected_nt=mag_nt,
            station_elev_deg=ev.elev_deg,
            tle_age_days=ev.tle_age_days,
            time_quality=ev.quality,
        )
        for frame, ev, mag_nt in zip(frames, evals, mag_values, strict=True)
    ]

    out_path = sat_dir / "orbit_context.csv"
    write_orbit_context(out_path, output_rows)
    return out_path


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for ``python -m backend.orbit <norad>``."""
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("orbit: expected exactly one <norad> integer argument", file=sys.stderr)
        return 1

    raw_norad = args[0]
    if not raw_norad.isascii() or not raw_norad.isdigit():
        print(f"orbit: invalid NORAD number: {raw_norad!r}", file=sys.stderr)
        return 1

    norad = int(raw_norad)
    if norad <= 0:
        print(f"orbit: NORAD number must be positive: {norad}", file=sys.stderr)
        return 1

    try:
        run_orbit(norad)
    except Exception as exc:
        reason = " ".join(str(exc).splitlines()).strip() or type(exc).__name__
        print(f"orbit: {reason}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
