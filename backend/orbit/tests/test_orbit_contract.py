"""Contract and CLI integration tests for backend.orbit."""

from __future__ import annotations

import csv
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
EXAMPLES_DATA_99999 = REPO_ROOT / "contracts" / "examples" / "data" / "99999"
EXAMPLES_RESULTS_99999 = REPO_ROOT / "contracts" / "examples" / "results" / "99999"

EXPECTED_HEADER = [
    "row",
    "export_utc",
    "observer",
    "frame_utc",
    "rx_illum",
    "rx_lat",
    "rx_lon",
    "rx_alt_km",
    "mag_expected_nt",
    "station_elev_deg",
    "tle_age_days",
    "time_quality",
]


def _copy_normalized_tree(src_dir: Path, dst_dir: Path, filenames: tuple[str, ...]) -> None:
    """Copy fixture files with CRLF normalized to LF so Windows checkouts pass LF checks."""
    dst_dir.mkdir(parents=True, exist_ok=True)
    for name in filenames:
        raw = (src_dir / name).read_bytes().replace(b"\r\n", b"\n")
        (dst_dir / name).write_bytes(raw)


def _env_for_tmp(tmp_path: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["ROSETTA_DATA_DIR"] = str(tmp_path / "data")
    env["ROSETTA_RESULTS_DIR"] = str(tmp_path / "results")
    return env


def test_orbit_99999_contract_idempotent_and_check_passes(tmp_path: Path) -> None:
    data_99999 = tmp_path / "data" / "99999"
    results_99999 = tmp_path / "results" / "99999"
    _copy_normalized_tree(EXAMPLES_DATA_99999, data_99999, ("frames.csv", "tle_history.json", "meta.json"))
    _copy_normalized_tree(EXAMPLES_RESULTS_99999, results_99999, ("status.json", "fields.json", "decoded.csv"))
    env = _env_for_tmp(tmp_path)

    first = subprocess.run(
        [sys.executable, "-m", "backend.orbit", "99999"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert first.returncode == 0, f"stderr: {first.stderr}"

    out_path = data_99999 / "orbit_context.csv"
    assert out_path.is_file()
    raw_first = out_path.read_bytes()
    assert b"\r" not in raw_first

    text = raw_first.decode("utf-8")
    rows = list(csv.reader(text.splitlines()))
    assert rows[0] == EXPECTED_HEADER
    assert len(rows) == 8  # 1 header + 7 data rows

    frame_lines = (data_99999 / "frames.csv").read_text(encoding="utf-8").splitlines()
    for idx, (row, frame_line) in enumerate(zip(rows[1:], frame_lines, strict=True)):
        parts = frame_line.split("|")
        assert row[0] == str(idx)
        assert row[1] == parts[0]
        assert row[2] == parts[3]
        assert row[3] == parts[0]
        assert row[4] in {"sunlit", "penumbra", "eclipse"}
        lat = float(row[5])
        lon = float(row[6])
        alt = float(row[7])
        mag = float(row[8])
        elev = float(row[9])
        tle_age = float(row[10])
        assert -90.0 <= lat <= 90.0
        assert -180.0 <= lon <= 180.0
        assert alt > 0.0
        assert 15_000.0 <= mag <= 70_000.0
        assert -90.0 <= elev <= 90.0
        assert tle_age >= 0.0
        assert row[11] in {"ok", "bad", "unchecked"}

    # Second run must be byte-identical
    second = subprocess.run(
        [sys.executable, "-m", "backend.orbit", "99999"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert second.returncode == 0, f"stderr: {second.stderr}"
    assert out_path.read_bytes() == raw_first

    # Black-box contract check
    check_res = subprocess.run(
        [sys.executable, "-m", "backend.check", "99999"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert check_res.returncode == 0, f"stdout: {check_res.stdout}\nstderr: {check_res.stderr}"


def test_missing_locator_writes_empty_elev_and_unchecked(tmp_path: Path) -> None:
    sat_dir = tmp_path / "data" / "99999"
    sat_dir.mkdir(parents=True)
    _copy_normalized_tree(EXAMPLES_DATA_99999, sat_dir, ("tle_history.json", "meta.json"))
    (sat_dir / "frames.csv").write_text(
        "2026-12-10 06:01:10|8A9082A0|9000001|STATION_NO_LOCATOR\n",
        encoding="utf-8",
        newline="\n",
    )
    env = _env_for_tmp(tmp_path)

    res = subprocess.run(
        [sys.executable, "-m", "backend.orbit", "99999"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"stderr: {res.stderr}"

    rows = list(csv.reader((sat_dir / "orbit_context.csv").read_text(encoding="utf-8").splitlines()))
    assert len(rows) == 2
    assert rows[1][9] == ""
    assert rows[1][11] == "unchecked"


@pytest.mark.parametrize(
    "cli_args",
    [
        [],
        ["abc"],
        ["-1"],
        ["0"],
        ["99998"],  # missing data/99998 directory
    ],
)
def test_cli_error_exits_nonzero_with_single_line_stderr(
    tmp_path: Path, cli_args: list[str]
) -> None:
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    env = _env_for_tmp(tmp_path)

    res = subprocess.run(
        [sys.executable, "-m", "backend.orbit", *cli_args],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert res.returncode != 0
    stderr = res.stderr.strip()
    assert stderr != ""
    assert len(stderr.splitlines()) == 1
