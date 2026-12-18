"""Unit tests for orbit propagation, coordinate transforms, shadow, elevation, and IGRF."""

from __future__ import annotations

import math
from datetime import datetime, timezone

import pytest

from backend.orbit.__main__ import run_orbit
from backend.orbit.io import TleRecord, read_tle_history
from backend.orbit.magnetic import compute_mag_expected_nt
from backend.orbit.propagate import (
    AU_KM,
    WGS84_A_KM,
    WGS84_B_KM,
    _geodetic_to_ecef_wgs84,
    classify_illumination,
    compile_tles,
    ecef_to_geodetic_wgs84,
    propagate_frame,
    station_elevation_deg,
    teme_to_ecef,
)

VALID_LINE1_DAY0 = "1 99999U 26999A   26344.25000000  .00010000  00000-0  45000-3 0  9999"
VALID_LINE2_DAY0 = "2 99999  97.4000 120.0000 0012000  90.0000 270.0000 15.20000000 12349"

VALID_LINE1_DAY1 = "1 99999U 26999A   26345.75000000  .00010000  00000-0  45000-3 0  9995"
VALID_LINE2_DAY1 = "2 99999  97.4000 121.5000 0012000  90.0000  95.0000 15.20000000 12575"

VALID_LINE1_DAY3 = "1 99999U 26999A   26347.50000000  .00010000  00000-0  45000-3 0  9990"
VALID_LINE2_DAY3 = "2 99999  97.4000 123.2000 0012000  90.0000 300.0000 15.20000000 12832"


def test_closest_tle_selection_and_age() -> None:
    tles = compile_tles(
        [
            TleRecord(
                epoch_utc=datetime(2026, 12, 10, 6, 0, 0, tzinfo=timezone.utc),
                line1=VALID_LINE1_DAY0,
                line2=VALID_LINE2_DAY0,
                source="satchecker",
            ),
            TleRecord(
                epoch_utc=datetime(2026, 12, 11, 18, 0, 0, tzinfo=timezone.utc),
                line1=VALID_LINE1_DAY1,
                line2=VALID_LINE2_DAY1,
                source="satchecker",
            ),
            TleRecord(
                epoch_utc=datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc),
                line1=VALID_LINE1_DAY3,
                line2=VALID_LINE2_DAY3,
                source="satnogs_network",
            ),
        ]
    )

    dt_near_day1 = datetime(2026, 12, 11, 19, 30, 0, tzinfo=timezone.utc)
    r_teme, age_days = propagate_frame(dt_near_day1, tles)
    assert len(r_teme) == 3
    assert all(math.isfinite(c) for c in r_teme)
    assert age_days == pytest.approx(1.5 / 24.0, abs=1e-9)


def test_skips_broken_tle_and_uses_next_closest() -> None:
    # Bad eccentricity >= 1.0 causes SGP4 error 4 at compilation
    broken_line1 = VALID_LINE1_DAY1
    broken_line2 = "2 99999  97.4000 121.5000 9999999  90.0000  95.0000 15.20000000 12575"

    tles = compile_tles(
        [
            TleRecord(
                epoch_utc=datetime(2026, 12, 10, 6, 0, 0, tzinfo=timezone.utc),
                line1=VALID_LINE1_DAY0,
                line2=VALID_LINE2_DAY0,
                source="satchecker",
            ),
            TleRecord(
                epoch_utc=datetime(2026, 12, 11, 18, 0, 0, tzinfo=timezone.utc),
                line1=broken_line1,
                line2=broken_line2,
                source="satchecker",
            ),
            TleRecord(
                epoch_utc=datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc),
                line1=VALID_LINE1_DAY3,
                line2=VALID_LINE2_DAY3,
                source="satnogs_network",
            ),
        ]
    )
    assert len(tles) == 2

    # Timestamp right at the broken TLE epoch should fall back to DAY0 (1.5 days away vs 1.75)
    dt_target = datetime(2026, 12, 11, 18, 0, 0, tzinfo=timezone.utc)
    _r_teme, age_days = propagate_frame(dt_target, tles)
    assert age_days == pytest.approx(1.5, abs=1e-9)


def test_skips_tle_failing_propagation_at_target_epoch() -> None:
    # Very high drag / near-decay TLE that compiles at its own epoch but decays 60 days later
    decaying_l1 = "1 99999U 26999A   26344.25000000  .15000000  00000-0  50000-1 0  9999"
    decaying_l2 = "2 99999  97.4000 120.0000 0012000  90.0000 270.0000 16.40000000 12349"

    tles = compile_tles(
        [
            TleRecord(
                epoch_utc=datetime(2026, 12, 10, 6, 0, 0, tzinfo=timezone.utc),
                line1=decaying_l1,
                line2=decaying_l2,
                source="satchecker",
            ),
            TleRecord(
                epoch_utc=datetime(2026, 12, 11, 18, 0, 0, tzinfo=timezone.utc),
                line1=VALID_LINE1_DAY1,
                line2=VALID_LINE2_DAY1,
                source="satchecker",
            ),
        ]
    )

    dt_late = datetime(2027, 2, 10, 6, 0, 0, tzinfo=timezone.utc)
    r_teme, age_days = propagate_frame(dt_late, tles)
    assert all(math.isfinite(c) for c in r_teme)
    expected_days = (dt_late - datetime(2026, 12, 11, 18, 0, 0, tzinfo=timezone.utc)).total_seconds() / 86400.0
    assert age_days == pytest.approx(expected_days, abs=1e-9)


def test_accepts_tle_with_different_norad_id(tmp_path) -> None:
    # Folder is 61784, while TLE internal NORAD ID is 98786
    sat_dir = tmp_path / "61784"
    sat_dir.mkdir(parents=True)
    (sat_dir / "frames.csv").write_text(
        "2026-12-10 06:01:10|8A9082A0|9000001|OE1XAB-JN88ee\n",
        encoding="utf-8",
        newline="\n",
    )
    tle_l1 = "1 98786U 24200A   26344.25000000  .00010000  00000-0  45000-3 0  9999"
    tle_l2 = "2 98786  97.4000 120.0000 0012000  90.0000 270.0000 15.20000000 12349"
    (sat_dir / "tle_history.json").write_text(
        '[\n'
        '  {\n'
        '    "epoch_utc": "2026-12-10T06:00:00Z",\n'
        f'    "line1": "{tle_l1}",\n'
        f'    "line2": "{tle_l2}",\n'
        '    "source": "satchecker"\n'
        '  }\n'
        ']\n',
        encoding="utf-8",
        newline="\n",
    )
    records = read_tle_history(sat_dir / "tle_history.json")
    compiled = compile_tles(records)
    assert len(compiled) == 1

    out_path = run_orbit(61784, data_dir=tmp_path)
    assert out_path.is_file()
    lines = out_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2


def test_teme_to_ecef_rotation_sign() -> None:
    # At GMST = +90 deg, Greenwich (+X_ECEF) is at +Y_ECI (90 deg east of vernal equinox)
    r_ecef = teme_to_ecef((0.0, 7000.0, 0.0), math.pi / 2.0)
    assert r_ecef[0] == pytest.approx(7000.0, abs=1e-9)
    assert r_ecef[1] == pytest.approx(0.0, abs=1e-9)
    assert r_ecef[2] == pytest.approx(0.0, abs=1e-9)


def test_ecef_to_geodetic_wgs84_accuracy_and_bounds() -> None:
    # Equator
    lat, lon, alt = ecef_to_geodetic_wgs84((WGS84_A_KM + 500.0, 0.0, 0.0))
    assert lat == pytest.approx(0.0, abs=1e-9)
    assert lon == pytest.approx(0.0, abs=1e-9)
    assert alt == pytest.approx(500.0, abs=1e-9)

    # Equator -90 deg lon
    lat, lon, alt = ecef_to_geodetic_wgs84((0.0, -(WGS84_A_KM + 400.0), 0.0))
    assert lat == pytest.approx(0.0, abs=1e-9)
    assert lon == pytest.approx(-90.0, abs=1e-9)
    assert alt == pytest.approx(400.0, abs=1e-9)

    # North & South poles
    lat_n, _lon_n, alt_n = ecef_to_geodetic_wgs84((0.0, 0.0, WGS84_B_KM + 550.0))
    assert lat_n == pytest.approx(90.0, abs=1e-9)
    assert alt_n == pytest.approx(550.0, abs=1e-9)

    lat_s, _lon_s, alt_s = ecef_to_geodetic_wgs84((0.0, 0.0, -(WGS84_B_KM + 550.0)))
    assert lat_s == pytest.approx(-90.0, abs=1e-9)
    assert alt_s == pytest.approx(550.0, abs=1e-9)

    # Mid-latitude round-trip & bounds
    for test_lat, test_lon, test_alt in [
        (48.2082, 16.3738, 520.0),
        (-33.4489, -70.6693, 780.0),
        (89.95, 179.9, 600.0),
    ]:
        ecef = _geodetic_to_ecef_wgs84(test_lat, test_lon, test_alt)
        got_lat, got_lon, got_alt = ecef_to_geodetic_wgs84(ecef)
        assert -90.0 <= got_lat <= 90.0
        assert -180.0 <= got_lon <= 180.0
        assert got_lat == pytest.approx(test_lat, abs=1e-7)
        assert got_lon == pytest.approx(test_lon, abs=1e-7)
        assert got_alt == pytest.approx(test_alt, abs=1e-6)


def test_classify_illumination_sunlit_eclipse_penumbra() -> None:
    r_sun = (AU_KM, 0.0, 0.0)

    # Subsolar LEO -> sunlit
    assert classify_illumination((6878.0, 0.0, 0.0), r_sun) == "sunlit"

    # Antisolar LEO directly behind Earth -> eclipse
    assert classify_illumination((-6878.0, 0.0, 0.0), r_sun) == "eclipse"

    # Grazing penumbra behind Earth: at anti_sun_dist=3000 km, r_umb ~ 6364.3 km, r_pen ~ 6392.2 km
    assert classify_illumination((-3000.0, 6378.0, 0.0), r_sun) == "penumbra"

    # Outside penumbra cone behind Earth -> sunlit
    assert classify_illumination((-6878.0, 6500.0, 0.0), r_sun) == "sunlit"


def test_station_elevation_deg_overhead_horizon_antipodal() -> None:
    station_lat = 48.1875
    station_lon = 16.375

    # Directly overhead at 500 km altitude
    sat_overhead = _geodetic_to_ecef_wgs84(station_lat, station_lon, 500.0)
    assert station_elevation_deg(sat_overhead, station_lat, station_lon) == pytest.approx(
        90.0, abs=1e-6
    )

    # Tangent on local horizon: move along local East vector from station surface
    sx, sy, sz = _geodetic_to_ecef_wgs84(station_lat, station_lon, 0.0)
    lon_rad = math.radians(station_lon)
    east_x, east_y, east_z = -math.sin(lon_rad), math.cos(lon_rad), 0.0
    sat_horizon = (sx + 2500.0 * east_x, sy + 2500.0 * east_y, sz + 2500.0 * east_z)
    assert station_elevation_deg(sat_horizon, station_lat, station_lon) == pytest.approx(
        0.0, abs=1e-6
    )

    # Antipodal mid-latitude satellite (WGS84 geodetic vs geocentric offset is ~0.19 deg)
    sat_antipodal = _geodetic_to_ecef_wgs84(-station_lat, station_lon - 180.0, 500.0)
    assert station_elevation_deg(sat_antipodal, station_lat, station_lon) == pytest.approx(
        -90.0, abs=0.5
    )

    # Exact nadir (-90 deg) for equatorial antipode
    eq_antipodal = _geodetic_to_ecef_wgs84(0.0, station_lon - 180.0, 500.0)
    assert station_elevation_deg(eq_antipodal, 0.0, station_lon) == pytest.approx(
        -90.0, abs=1e-6
    )


def test_compute_mag_expected_nt_leo_range_and_batching() -> None:
    assert compute_mag_expected_nt([], [], [], []) == []

    lats = [0.0, 48.2, -75.0, 48.2]
    lons = [-50.0, 16.4, 120.0, 16.4]
    alts = [500.0, 520.0, 550.0, 520.0]
    dates = [
        datetime(2026, 12, 10, 6, 1, 10, tzinfo=timezone.utc),
        datetime(2026, 12, 10, 18, 30, 0, tzinfo=timezone.utc),
        datetime(2026, 12, 11, 19, 55, 3, tzinfo=timezone.utc),
        datetime(2026, 12, 12, 12, 0, 0, tzinfo=timezone.utc),
    ]
    mags = compute_mag_expected_nt(lats, lons, alts, dates)
    assert len(mags) == 4
    for mag in mags:
        assert 20_000.0 <= mag <= 65_000.0
