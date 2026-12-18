"""Orbit calculations: the command ``python -m backend.orbit <norad>``."""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

from .io import (
    OrbitContextRow,
    read_frames,
    read_tle_history,
    resolve_data_dir,
    write_orbit_context,
)
from .locator import parse_observer_locator
from .magnetic import compute_mag_expected_nt
from .propagate import (
    classify_illumination,
    compile_tles,
    datetime_to_jday,
    ecef_to_geodetic_wgs84,
    gmst_rad,
    propagate_frame,
    station_elevation_deg,
    sun_position_eci_km,
    teme_to_ecef,
)

MIN_ELEVATION_OK_DEG = -2.0


def run_orbit(norad: int, data_dir: Path | None = None) -> Path:
    """Compute ``orbit_context.csv`` for ``norad`` and return the written path."""
    if isinstance(norad, bool) or not isinstance(norad, int) or norad <= 0:
        raise ValueError(f"NORAD ID must be a positive integer, got {norad!r}")

    base_dir = data_dir if data_dir is not None else resolve_data_dir()
    sat_dir = base_dir / str(norad)
    frames = read_frames(sat_dir / "frames.csv")
    tle_records = read_tle_history(sat_dir / "tle_history.json")
    compiled_tles = compile_tles(tle_records)

    lats_deg: list[float] = []
    lons_deg: list[float] = []
    alts_km: list[float] = []
    dates_utc: list[datetime] = []
    illums: list[str] = []
    elevations: list[float | None] = []
    tle_ages_days: list[float] = []
    qualities: list[str] = []

    for frame in frames:
        r_teme, tle_age_days = propagate_frame(frame.dt_utc, compiled_tles)
        jd, fr = datetime_to_jday(frame.dt_utc)
        gmst = gmst_rad(jd, fr)
        r_ecef = teme_to_ecef(r_teme, gmst)
        lat_deg, lon_deg, alt_km = ecef_to_geodetic_wgs84(r_ecef)
        r_sun = sun_position_eci_km(jd, fr)
        illum = classify_illumination(r_teme, r_sun)

        station_coords = parse_observer_locator(frame.observer)
        if station_coords is None:
            elev_deg: float | None = None
            quality = "unchecked"
        else:
            elev_deg = station_elevation_deg(r_ecef, station_coords[0], station_coords[1])
            quality = "ok" if elev_deg >= MIN_ELEVATION_OK_DEG else "bad"

        lats_deg.append(lat_deg)
        lons_deg.append(lon_deg)
        alts_km.append(alt_km)
        dates_utc.append(frame.dt_utc)
        illums.append(illum)
        elevations.append(elev_deg)
        tle_ages_days.append(tle_age_days)
        qualities.append(quality)

    mag_values = compute_mag_expected_nt(lats_deg, lons_deg, alts_km, dates_utc)

    output_rows = [
        OrbitContextRow(
            row=frame.row,
            export_utc=frame.export_utc,
            observer=frame.observer,
            frame_utc=frame.export_utc,
            rx_illum=illum,
            rx_lat=lat_deg,
            rx_lon=lon_deg,
            rx_alt_km=alt_km,
            mag_expected_nt=mag_nt,
            station_elev_deg=elev_deg,
            tle_age_days=tle_age_days,
            time_quality=quality,
        )
        for frame, illum, lat_deg, lon_deg, alt_km, mag_nt, elev_deg, tle_age_days, quality in zip(
            frames,
            illums,
            lats_deg,
            lons_deg,
            alts_km,
            mag_values,
            elevations,
            tle_ages_days,
            qualities,
            strict=True,
        )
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
