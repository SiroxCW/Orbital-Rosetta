"""Tests for whole-hour station clock offset detection and orbit context correction."""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from backend.orbit.__main__ import run_orbit
from backend.orbit.clock import MIN_BAD_ROWS_FOR_CLOCK_FIX

REPO_ROOT = Path(__file__).resolve().parents[3]
EXAMPLES_DATA_99999 = REPO_ROOT / "contracts" / "examples" / "data" / "99999"

# Real overhead passes over EXAMPLE1-JN88ee (48.1875 N, 16.375 E) for the 99999 TLEs:
# - Day pass: 2026-12-10 14:26:00..14:30:00 UTC (peak ~56.5 deg)
# - Night pass: 2026-12-11 01:34:00..01:37:00 UTC (peak ~38.4 deg)
# - Day pass 2: 2026-12-11 14:34:00..14:38:00 UTC (peak ~46.2 deg)
PASS_DAY_1 = [
    datetime(2026, 12, 10, 14, 26, 0, tzinfo=timezone.utc) + timedelta(seconds=30 * i)
    for i in range(9)
]
PASS_NIGHT_1 = [
    datetime(2026, 12, 11, 1, 34, 0, tzinfo=timezone.utc) + timedelta(seconds=30 * i)
    for i in range(7)
]
PASS_DAY_2 = [
    datetime(2026, 12, 11, 14, 34, 0, tzinfo=timezone.utc) + timedelta(seconds=30 * i)
    for i in range(9)
]
# Satellite is deeply below horizon over JN88ee at both 0h (-73.4 deg) and -2h (-33.6 deg).
UNFIXABLE_TIME = datetime(2026, 12, 10, 18, 20, 0, tzinfo=timezone.utc)


def _fmt_csv_utc(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _fmt_json_utc(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_dataset(
    root: Path,
    norad: int,
    rows: list[tuple[datetime, str]],
    *,
    include_meta: bool = False,
) -> Path:
    sat_dir = root / "data" / str(norad)
    sat_dir.mkdir(parents=True, exist_ok=True)

    tle_bytes = (EXAMPLES_DATA_99999 / "tle_history.json").read_bytes().replace(b"\r\n", b"\n")
    (sat_dir / "tle_history.json").write_bytes(tle_bytes)

    frame_lines = [
        f"{_fmt_csv_utc(dt)}|8A9082A0988A608A|900{idx:04d}|{observer}\n"
        for idx, (dt, observer) in enumerate(rows)
    ]
    (sat_dir / "frames.csv").write_text("".join(frame_lines), encoding="utf-8", newline="\n")

    if include_meta:
        times = [dt for dt, _ in rows]
        meta = {
            "norad": norad,
            "name": "Example-Sat",
            "message_count": len(rows),
            "first_message_utc": _fmt_json_utc(min(times)),
            "last_message_utc": _fmt_json_utc(max(times)),
            "fetched_at_utc": "2026-12-18T12:00:00Z",
            "source": "api",
        }
        (sat_dir / "meta.json").write_text(
            json.dumps(meta, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )

    return sat_dir


def _read_orbit_rows(csv_path: Path) -> list[dict[str, str]]:
    raw = csv_path.read_bytes()
    assert b"\r" not in raw
    lines = raw.decode("utf-8").splitlines()
    return list(csv.DictReader(lines))


def test_negative_hour_shift_fixed_and_check_passes(tmp_path: Path) -> None:
    # 9 frames recorded 2 hours late -> shift of -2h restores overhead pass.
    # Also include an unshifted reference station at the same locator to verify
    # all orbital quantities on fixed_-2h rows are computed at frame_utc.
    station_late = "LATE2H-JN88ee"
    station_ref = "REF0H-JN88ee"
    rows = [(dt + timedelta(hours=2), station_late) for dt in PASS_DAY_1] + [
        (dt, station_ref) for dt in PASS_DAY_1
    ]
    sat_dir = _write_dataset(tmp_path, 99999, rows, include_meta=True)

    env = os.environ.copy()
    env["ROSETTA_DATA_DIR"] = str(tmp_path / "data")
    env["ROSETTA_RESULTS_DIR"] = str(tmp_path / "results")

    orbit_res = subprocess.run(
        [sys.executable, "-m", "backend.orbit", "99999"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert orbit_res.returncode == 0, f"stderr: {orbit_res.stderr}"

    check_res = subprocess.run(
        [sys.executable, "-m", "backend.check", "99999"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert check_res.returncode == 0, f"stdout: {check_res.stdout}\nstderr: {check_res.stderr}"

    out_rows = _read_orbit_rows(sat_dir / "orbit_context.csv")
    assert len(out_rows) == len(rows)

    late_rows = out_rows[: len(PASS_DAY_1)]
    ref_rows = out_rows[len(PASS_DAY_1) :]
    for dt_true, late_row, ref_row in zip(PASS_DAY_1, late_rows, ref_rows, strict=True):
        assert late_row["export_utc"] == _fmt_csv_utc(dt_true + timedelta(hours=2))
        assert late_row["frame_utc"] == _fmt_csv_utc(dt_true)
        assert late_row["time_quality"] == "fixed_-2h"
        assert float(late_row["station_elev_deg"]) >= -2.0

        assert ref_row["time_quality"] == "ok"
        assert late_row["rx_illum"] == ref_row["rx_illum"]
        assert late_row["rx_lat"] == ref_row["rx_lat"]
        assert late_row["rx_lon"] == ref_row["rx_lon"]
        assert late_row["rx_alt_km"] == ref_row["rx_alt_km"]
        assert late_row["mag_expected_nt"] == ref_row["mag_expected_nt"]
        assert late_row["station_elev_deg"] == ref_row["station_elev_deg"]
        assert late_row["tle_age_days"] == ref_row["tle_age_days"]


def test_positive_hour_shift_fixed(tmp_path: Path) -> None:
    # 10 frames across two passes recorded 1 hour early -> shift of +1h fixes them.
    # Using two passes separated by ~11h breaks the 12h sun-synchronous ambiguity.
    true_times = PASS_DAY_1[:5] + PASS_NIGHT_1[:5]
    rows = [(dt - timedelta(hours=1), "EARLY1H-JN88ee") for dt in true_times]
    _write_dataset(tmp_path, 99999, rows)

    out_path = run_orbit(99999, data_dir=tmp_path / "data")
    out_rows = _read_orbit_rows(out_path)
    assert len(out_rows) == 10

    for dt_true, out_row in zip(true_times, out_rows, strict=True):
        assert out_row["export_utc"] == _fmt_csv_utc(dt_true - timedelta(hours=1))
        assert out_row["frame_utc"] == _fmt_csv_utc(dt_true)
        assert out_row["time_quality"] == "fixed_+1h"
        assert float(out_row["station_elev_deg"]) >= -2.0


def test_mixed_station_preserves_ok_and_unfixable_bad_and_unchecked(tmp_path: Path) -> None:
    station = "MIXED-JN88ee"
    station_no_loc = "NOLOC"

    ok_times = PASS_NIGHT_1[:3]
    fixable_times = PASS_DAY_1[:7]
    rows: list[tuple[datetime, str]] = (
        [(dt, station) for dt in ok_times]
        + [(dt + timedelta(hours=2), station) for dt in fixable_times]
        + [(UNFIXABLE_TIME, station)]
        + [(UNFIXABLE_TIME, station_no_loc)]
    )
    _write_dataset(tmp_path, 99999, rows)

    out_path = run_orbit(99999, data_dir=tmp_path / "data")
    out_rows = _read_orbit_rows(out_path)
    assert len(out_rows) == len(rows)

    for idx, dt_true in enumerate(ok_times):
        assert out_rows[idx]["time_quality"] == "ok"
        assert out_rows[idx]["export_utc"] == _fmt_csv_utc(dt_true)
        assert out_rows[idx]["frame_utc"] == _fmt_csv_utc(dt_true)

    offset_fix = len(ok_times)
    for i, dt_true in enumerate(fixable_times):
        row = out_rows[offset_fix + i]
        assert row["time_quality"] == "fixed_-2h"
        assert row["export_utc"] == _fmt_csv_utc(dt_true + timedelta(hours=2))
        assert row["frame_utc"] == _fmt_csv_utc(dt_true)
        assert float(row["station_elev_deg"]) >= -2.0

    unfixable_row = out_rows[offset_fix + len(fixable_times)]
    assert unfixable_row["time_quality"] == "bad"
    assert unfixable_row["export_utc"] == _fmt_csv_utc(UNFIXABLE_TIME)
    assert unfixable_row["frame_utc"] == _fmt_csv_utc(UNFIXABLE_TIME)
    assert float(unfixable_row["station_elev_deg"]) < -2.0

    unchecked_row = out_rows[-1]
    assert unchecked_row["time_quality"] == "unchecked"
    assert unchecked_row["export_utc"] == _fmt_csv_utc(UNFIXABLE_TIME)
    assert unchecked_row["frame_utc"] == _fmt_csv_utc(UNFIXABLE_TIME)
    assert unchecked_row["station_elev_deg"] == ""


def test_too_few_bad_rows_not_fixed(tmp_path: Path) -> None:
    count = MIN_BAD_ROWS_FOR_CLOCK_FIX - 1
    assert count == 4
    rows = [(dt + timedelta(hours=2), "FEW4-JN88ee") for dt in PASS_DAY_1[:count]]
    _write_dataset(tmp_path, 99999, rows)

    out_path = run_orbit(99999, data_dir=tmp_path / "data")
    out_rows = _read_orbit_rows(out_path)
    assert len(out_rows) == count

    for dt_true, out_row in zip(PASS_DAY_1[:count], out_rows, strict=True):
        expected_export = _fmt_csv_utc(dt_true + timedelta(hours=2))
        assert out_row["time_quality"] == "bad"
        assert out_row["export_utc"] == expected_export
        assert out_row["frame_utc"] == expected_export


def test_ambiguous_offsets_not_fixed(tmp_path: Path) -> None:
    # 4 frames shifted +2h and 4 frames shifted -3h -> max hit rate is 0.50 (< 0.70) and margin 0.0.
    rows = [(dt + timedelta(hours=2), "AMBIG-JN88ee") for dt in PASS_DAY_1[:4]] + [
        (dt - timedelta(hours=3), "AMBIG-JN88ee") for dt in PASS_DAY_2[:4]
    ]
    _write_dataset(tmp_path, 99999, rows)

    out_path = run_orbit(99999, data_dir=tmp_path / "data")
    out_rows = _read_orbit_rows(out_path)
    assert len(out_rows) == 8

    for (dt_export, _), out_row in zip(rows, out_rows, strict=True):
        expected_export = _fmt_csv_utc(dt_export)
        assert out_row["time_quality"] == "bad"
        assert out_row["export_utc"] == expected_export
        assert out_row["frame_utc"] == expected_export


def test_clock_fix_idempotent(tmp_path: Path) -> None:
    rows = (
        [(dt, "MIXED-JN88ee") for dt in PASS_NIGHT_1[:2]]
        + [(dt + timedelta(hours=2), "MIXED-JN88ee") for dt in PASS_DAY_1[:6]]
        + [(UNFIXABLE_TIME, "MIXED-JN88ee")]
    )
    _write_dataset(tmp_path, 99999, rows)

    first_path = run_orbit(99999, data_dir=tmp_path / "data")
    first_bytes = first_path.read_bytes()
    assert b"\r" not in first_bytes

    second_path = run_orbit(99999, data_dir=tmp_path / "data")
    second_bytes = second_path.read_bytes()
    assert second_bytes == first_bytes


def test_clock_shift_survives_sgp4_value_error(monkeypatch) -> None:
    from backend.orbit.clock import detect_station_clock_shifts
    from backend.orbit.io import FrameRow
    from backend.orbit.propagate import make_station_geometry, station_elevation_deg, station_elevation_from_geometry

    # Verify StationGeometry matches station_elevation_deg exactly.
    sat_pos = (4500.0, 1200.0, 5000.0)
    geom = make_station_geometry(48.1875, 16.375)
    assert station_elevation_from_geometry(sat_pos, geom) == station_elevation_deg(sat_pos, 48.1875, 16.375)

    frames = [
        FrameRow(i, "2026-12-10 06:00:00", datetime(2026, 12, 10, 6, i, 0, tzinfo=timezone.utc), "S-JN88ee")
        for i in range(6)
    ]

    def fail_propagate(*_args, **_kwargs):
        raise ValueError("SGP4 failed")

    monkeypatch.setattr("backend.orbit.clock.propagate_to_ecef", fail_propagate)
    shifts = detect_station_clock_shifts({"S-JN88ee": frames}, {"S-JN88ee": (48.1875, 16.375)}, [])
    assert shifts == {}


def test_naive_datetime_rejected_by_propagate_and_magnetic() -> None:
    from backend.orbit.magnetic import compute_mag_expected_nt
    from backend.orbit.propagate import propagate_frame, propagate_to_ecef

    naive = datetime(2026, 12, 10, 6, 0, 0)
    for fn in (propagate_frame, propagate_to_ecef):
        try:
            fn(naive, [])
        except ValueError as exc:
            assert "naive" in str(exc).lower()
        else:
            raise AssertionError(f"{fn.__name__} accepted a naive datetime")

    try:
        compute_mag_expected_nt([48.0], [16.0], [500.0], [naive])
    except ValueError as exc:
        assert "timezone-aware" in str(exc).lower()
    else:
        raise AssertionError("compute_mag_expected_nt accepted a naive datetime")


def test_horizon_grazing_tail_not_falsely_shifted_and_out_of_range_igrf_dates_safe(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from backend.orbit.io import read_frames
    from backend.orbit.magnetic import compute_mag_expected_nt

    # 1. Blank line in frames.csv must raise ValueError rather than shifting row identities.
    bad_frames_csv = tmp_path / "bad_frames.csv"
    bad_frames_csv.write_text(
        "2026-12-10 14:25:00|8A90|1|S-JN88ee\n\n2026-12-10 14:26:00|8A90|2|S-JN88ee\n",
        encoding="utf-8",
        newline="\n",
    )
    with pytest.raises(ValueError):
        read_frames(bad_frames_csv)

    # 2. Grazing tail right after an `ok` pass (-3.35 deg) must remain `bad`, not falsely shifted +9h.
    tail_times = [datetime(2026, 12, 10, 14, 35, s * 2, tzinfo=timezone.utc) for s in range(6)]
    rows = [(dt, "TAIL-JN88ee") for dt in PASS_DAY_1[:3]] + [(dt, "TAIL-JN88ee") for dt in tail_times]
    _write_dataset(tmp_path, 99999, rows)
    out_rows = _read_orbit_rows(run_orbit(99999, data_dir=tmp_path / "data"))
    assert [r["time_quality"] for r in out_rows[:3]] == ["ok", "ok", "ok"]
    assert [r["time_quality"] for r in out_rows[3:]] == ["bad"] * 6

    # 3. Corrupt timestamps < 1900 and >= 2030 neither crash IGRF with NaN nor print warnings to stdout.
    mags = compute_mag_expected_nt(
        [48.2, 48.2],
        [16.3, 16.3],
        [500.0, 500.0],
        [
            datetime(1850, 1, 1, 0, 0, 0, tzinfo=timezone.utc),
            datetime(2038, 1, 19, 3, 14, 7, tzinfo=timezone.utc),
        ],
    )
    assert len(mags) == 2 and all(m > 0 for m in mags)
    assert capsys.readouterr().out == ""
