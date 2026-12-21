"""The contract check accepts contracts/examples/ and notices broken files."""

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from backend.check.checks import REPO_ROOT, FileResult, check_satellite, check_shortlist

EXAMPLES = REPO_ROOT / "contracts" / "examples"
SATELLITE_FILES = [
    "frames.csv",
    "tle_history.json",
    "meta.json",
    "orbit_context.csv",
    "status.json",
    "fields.json",
    "decoded.csv",
]


def run_check(target: str, data_dir: Path, results_dir: Path) -> subprocess.CompletedProcess[str]:
    environment = {**os.environ, "ROSETTA_DATA_DIR": str(data_dir), "ROSETTA_RESULTS_DIR": str(results_dir)}
    return subprocess.run(
        [sys.executable, "-m", "backend.check", target],
        cwd=REPO_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


def write(path: Path, text: str) -> None:
    # Python on Windows turns "\n" into "\r\n" unless it is told not to, and
    # the contract allows only "\n".
    path.write_text(text, encoding="utf-8", newline="\n")


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    """A copy of the examples that a test may break."""
    shutil.copytree(EXAMPLES / "data", tmp_path / "data")
    shutil.copytree(EXAMPLES / "results", tmp_path / "results")
    return tmp_path


def problems_of(results: list[FileResult], file_name: str) -> list[str]:
    (result,) = [result for result in results if result.path.name == file_name]
    assert result.problems is not None, f"{file_name} was not found"
    return result.problems


# --- the examples pass -------------------------------------------------------


def test_command_accepts_the_example_satellite() -> None:
    done = run_check("99999", EXAMPLES / "data", EXAMPLES / "results")
    assert done.returncode == 0, done.stdout + done.stderr
    ok_lines = [line for line in done.stdout.splitlines() if line.startswith("ok ")]
    assert [Path(line.split()[1]).name for line in ok_lines] == SATELLITE_FILES


def test_example_shortlist_is_accepted() -> None:
    results = check_shortlist(EXAMPLES / "satellites.json", EXAMPLES / "data" / "shortlist.json")
    assert [result.problems for result in results] == [[], []]


def test_command_accepts_the_committed_shortlist(tmp_path: Path) -> None:
    done = run_check("shortlist", tmp_path, tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "ok      satellites.json" in done.stdout
    assert "absent" in done.stdout


# --- the command fails loudly ------------------------------------------------


def test_command_fails_when_there_is_nothing_to_check(tmp_path: Path) -> None:
    done = run_check("99999", tmp_path, tmp_path)
    assert done.returncode == 1
    assert "nothing was checked" in done.stderr


def test_command_fails_and_names_the_broken_file(copy: Path) -> None:
    meta = copy / "data" / "99999" / "meta.json"
    write(meta, meta.read_text(encoding="utf-8").replace('"message_count": 7', '"message_count": 8'))
    done = run_check("99999", copy / "data", copy / "results")
    assert done.returncode == 1
    assert "meta.json" in done.stderr
    assert "message_count is 8, frames.csv has 7 rows" in done.stdout


@pytest.mark.parametrize("target", ["", "abc", "61784x", "-1"])
def test_command_rejects_what_is_not_a_satellite_number(target: str, tmp_path: Path) -> None:
    done = run_check(target, tmp_path, tmp_path)
    assert done.returncode == 2
    assert "usage" in done.stderr


# --- every rule of section 6 notices its violation ---------------------------


def replace_in(file: str, old: str, new: str) -> Callable[[Path], None]:
    def change(copy: Path) -> None:
        path = copy / file
        text = path.read_text(encoding="utf-8")
        assert old in text, f"{old!r} is not in {file}"
        write(path, text.replace(old, new, 1))

    return change


def edit_json(file: str, edit: Callable[[object], None]) -> Callable[[Path], None]:
    def change(copy: Path) -> None:
        path = copy / file
        value = json.loads(path.read_text(encoding="utf-8"))
        edit(value)
        write(path, json.dumps(value))

    return change


def drop_last_line(file: str) -> Callable[[Path], None]:
    def change(copy: Path) -> None:
        path = copy / file
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        write(path, "".join(lines[:-1]))

    return change


FRAMES = "data/99999/frames.csv"
META = "data/99999/meta.json"
TLES = "data/99999/tle_history.json"
ORBIT = "data/99999/orbit_context.csv"
STATUS = "results/99999/status.json"
FIELDS = "results/99999/fields.json"
DECODED = "results/99999/decoded.csv"

VIOLATIONS = [
    # (what the test is called, how to break the copy, file that must fail, text of the problem)
    ("frames_three_parts", replace_in(FRAMES, "|9000001|", "|"), "frames.csv", "row 0: 3 parts instead of 4"),
    ("frames_bad_time", replace_in(FRAMES, "2026-12-10 06:01:10", "2026-12-10T06:01:10Z"), "frames.csv", "part 1"),
    ("frames_impossible_time", replace_in(FRAMES, "2026-12-10 06:01:10", "2026-13-10 06:01:10"), "frames.csv", "part 1"),
    ("frames_odd_hex", replace_in(FRAMES, "|8A90", "|8A9"), "frames.csv", "row 0: part 2"),
    ("frames_not_hex", replace_in(FRAMES, "|8A90", "|8G90"), "frames.csv", "row 0: part 2"),
    ("frames_windows_line_ends", replace_in(FRAMES, "\n", "\r\n"), "frames.csv", "line ends"),
    ("broken_frames_block_the_rest", replace_in(FRAMES, "|8A90", "|8A9"), "orbit_context.csv", "frames.csv has problems"),
    ("meta_wrong_count", replace_in(META, '"message_count": 7', '"message_count": 6'), "meta.json", "message_count is 6"),
    ("meta_wrong_first_time", replace_in(META, "06:01:10Z", "06:01:11Z"), "meta.json", "first_message_utc"),
    ("meta_wrong_satellite", replace_in(META, "99999", "99998"), "meta.json", "the folder is 99999"),
    ("meta_extra_key", replace_in(META, '"source"', '"extra": 1, "source"'), "meta.json", "extra"),
    ("meta_local_time", replace_in(META, "11:20:00Z", "12:20:00+01:00"), "meta.json", "fetched_at_utc"),
    ("tles_unsorted", edit_json(TLES, lambda records: records.reverse()), "tle_history.json", "not later"),
    ("tles_twice", edit_json(TLES, lambda records: records.append(records[-1])), "tle_history.json", "not later"),
    ("tles_empty", edit_json(TLES, lambda records: records.clear()), "tle_history.json", "$"),
    ("tles_wrong_epoch", replace_in(TLES, "2026-12-10T06:00:00Z", "2026-12-10T07:00:00Z"), "tle_history.json", "line1 says 2026-12-10T06:00:00Z"),
    ("tles_short_line", replace_in(TLES, " 12349", " 1234"), "tle_history.json", "line2"),
    ("orbit_renamed_column", replace_in(ORBIT, ",tle_age_days,", ",tle_age,"), "orbit_context.csv", "the columns are"),
    ("orbit_missing_row", drop_last_line(ORBIT), "orbit_context.csv", "has 6 rows, frames.csv has 7"),
    ("orbit_wrong_row_number", replace_in(ORBIT, "\n1,2026", "\n9,2026"), "orbit_context.csv", "row 1: row is '9'"),
    ("orbit_wrong_observer", replace_in(ORBIT, "EXAMPLE2-JO62qm", "EXAMPLE2"), "orbit_context.csv", "row 2: observer"),
    ("orbit_wrong_export_time", replace_in(ORBIT, "1,2026-12-10 06:01:40", "1,2026-12-10 06:01:39"), "orbit_context.csv", "row 1: export_utc"),
    ("orbit_unknown_illumination", replace_in(ORBIT, "sunlit", "day"), "orbit_context.csv", "row 0: rx_illum is 'day'"),
    ("orbit_unknown_quality", replace_in(ORBIT, ",ok\n", ",good\n"), "orbit_context.csv", "row 0: time_quality is 'good'"),
    ("orbit_time_moved_without_fix", replace_in(ORBIT, "EXAMPLE1-JN88ee,2026-12-10 06:01:10", "EXAMPLE1-JN88ee,2026-12-10 05:01:10"), "orbit_context.csv", "does not fit time_quality 'ok'"),
    ("orbit_fix_by_wrong_amount", replace_in(ORBIT, "fixed_-2h", "fixed_-3h"), "orbit_context.csv", "does not fit time_quality 'fixed_-3h'"),
    ("orbit_nan", replace_in(ORBIT, "38950", "NaN"), "orbit_context.csv", "row 0: mag_expected_nt is 'NaN'"),
    ("orbit_empty_position", replace_in(ORBIT, "51.2,14.8", ",14.8"), "orbit_context.csv", "row 0: rx_lat is ''"),
    ("orbit_latitude_out_of_range", replace_in(ORBIT, "51.2,14.8", "91.2,14.8"), "orbit_context.csv", "row 0: rx_lat is '91.2'"),
    ("orbit_negative_tle_age", replace_in(ORBIT, "41.5,0.0,ok", "41.5,-0.5,ok"), "orbit_context.csv", "row 0: tle_age_days is '-0.5'"),
    ("orbit_dash_for_no_value", replace_in(ORBIT, "41.5,0.0,ok", "-,0.0,ok"), "orbit_context.csv", "row 0: station_elev_deg is '-'"),
    ("status_extra_key", edit_json(STATUS, lambda status: status.update(extra=1)), "status.json", "extra"),
    ("status_missing_key", edit_json(STATUS, lambda status: status.pop("message")), "status.json", "message"),
    ("status_wrong_satellite", edit_json(STATUS, lambda status: status.update(norad=5)), "status.json", "the folder is 99999"),
    ("status_running_without_stage", edit_json(STATUS, lambda status: status.update(stage=None, step=None, step_name=None)), "status.json", "state is running and stage is None"),
    ("status_stage_when_finished", edit_json(STATUS, lambda status: status.update(state="decoded")), "status.json", "state is decoded and stage is pipeline"),
    ("status_wrong_step_name", edit_json(STATUS, lambda status: status.update(step_name="Sort messages")), "status.json", "step is 4 and step_name is 'Sort messages'"),
    ("status_step_outside_pipeline", edit_json(STATUS, lambda status: status.update(stage="orbit")), "status.json", "outside of stage pipeline"),
    ("status_not_checked_on_disk", edit_json(STATUS, lambda status: status.update(state="not_checked", stage=None, step=None, step_name=None)), "status.json", "never written"),
    ("fields_empty_evidence", replace_in(FIELDS, "Readable text that contains the satellite's name.", ""), "fields.json", "evidence"),
    ("fields_guessed_independence", replace_in(FIELDS, '"independent": "yes"', '"independent": "maybe"'), "fields.json", "independent"),
    ("fields_wrong_satellite", replace_in(FIELDS, '"norad": 99999', '"norad": 5'), "fields.json", "the folder is 99999"),
    ("decoded_missing_fixed_column", replace_in(DECODED, ",duplicate,", ",dup,"), "decoded.csv", "fixed columns ['duplicate']"),
    ("decoded_missing_field_column", replace_in(DECODED, ",temp_c", ",temperature"), "decoded.csv", "column 'temp_c' is named in fields.json"),
    ("decoded_unknown_frame_row", replace_in(DECODED, "\n6,2026", "\n7,2026"), "decoded.csv", "frame_row '7' is not a row of frames.csv"),
    ("decoded_frame_left_out", drop_last_line(DECODED), "decoded.csv", "row 6 of frames.csv has no row here"),
    ("decoded_duplicate_not_0_or_1", replace_in(DECODED, ",ok,0,32", ",ok,yes,32"), "decoded.csv", "line 2: duplicate is 'yes'"),
    ("decoded_unknown_quality", replace_in(DECODED, ",bad,0", ",wrong,0"), "decoded.csv", "line 8: time_quality is 'wrong'"),
    ("decoded_unknown_illumination", replace_in(DECODED, ",,sunlit", ",,light"), "decoded.csv", "line 2: rx_illum is 'light'"),
    ("decoded_record_from_the_future", replace_in(DECODED, "STATUS,0,,sunlit", "STATUS,0,2026-12-10 06:11:11,sunlit"), "decoded.csv", "more than 10 minutes later"),
    ("decoded_needs_fields", lambda copy: (copy / FIELDS).unlink(), "decoded.csv", "fields.json were not checked"),
]


@pytest.mark.parametrize(
    ("change", "file_name", "expected"),
    [violation[1:] for violation in VIOLATIONS],
    ids=[violation[0] for violation in VIOLATIONS],
)
def test_violation_is_noticed(copy: Path, change: Callable[[Path], None], file_name: str, expected: str) -> None:
    change(copy)
    problems = problems_of(check_satellite(99999, copy / "data", copy / "results"), file_name)
    assert any(expected in problem for problem in problems), problems


def test_record_made_ten_minutes_after_reception_is_still_allowed(copy: Path) -> None:
    replace_in(DECODED, "STATUS,0,,sunlit", "STATUS,0,2026-12-10 06:11:10,sunlit")(copy)
    assert problems_of(check_satellite(99999, copy / "data", copy / "results"), "decoded.csv") == []


def test_whole_numbers_may_be_written_with_a_decimal(copy: Path) -> None:
    replace_in(DECODED, "\n0,2026-12-10 06:01:10,EXAMPLE1-JN88ee,ok,0,32", "\n0.0,2026-12-10 06:01:10,EXAMPLE1-JN88ee,ok,0.0,32.0")(copy)
    assert problems_of(check_satellite(99999, copy / "data", copy / "results"), "decoded.csv") == []


def test_columns_are_found_by_name_not_by_position(copy: Path) -> None:
    path = copy / ORBIT
    rows = [line.split(",") for line in path.read_text(encoding="utf-8").splitlines()]
    write(path, "".join(",".join(reversed(row)) + "\n" for row in rows))
    assert problems_of(check_satellite(99999, copy / "data", copy / "results"), "orbit_context.csv") == []


def test_orbit_context_without_frames_cannot_pass(copy: Path) -> None:
    (copy / FRAMES).unlink()
    results = check_satellite(99999, copy / "data", copy / "results")
    assert problems_of(results, "orbit_context.csv") == ["cannot be checked: frames.csv is missing"]


def test_shortlist_in_another_order_than_satellites_json(tmp_path: Path) -> None:
    satellites = tmp_path / "satellites.json"
    write(satellites, "[99998, 99999]")
    results = check_shortlist(satellites, EXAMPLES / "data" / "shortlist.json")
    assert results[0].problems == []
    assert results[1].problems == ["lists [99999, 99998], satellites.json lists [99998, 99999]"]


def test_shortlist_with_a_number_twice(tmp_path: Path) -> None:
    satellites = tmp_path / "satellites.json"
    write(satellites, "[99999, 99999]")
    results = check_shortlist(satellites, tmp_path / "shortlist.json")
    assert results[0].problems
    assert results[1].problems is None


def test_git_writes_unix_line_ends_on_every_system() -> None:
    """Git for Windows checked out the examples with "\r\n" and the check failed."""
    files = ["contracts/examples/data/99999/frames.csv", "contracts/examples/results/99999/decoded.csv", "satellites.json"]
    try:
        done = subprocess.run(
            ["git", "check-attr", "eol", "--", *files], cwd=REPO_ROOT, capture_output=True, text=True, check=False
        )
    except FileNotFoundError:
        pytest.skip("git is not installed")
    if done.returncode != 0:
        pytest.skip("this folder is not a git checkout")
    assert done.stdout.splitlines() == [f"{file}: eol: lf" for file in files]


def test_tle_epoch_rejects_nan_and_inf() -> None:
    from backend.check.checks import tle_epoch

    assert tle_epoch("1 99999U 24001A   24nan.000000  .00000000  00000-0  00000-0 0  9990") is None
    assert tle_epoch("1 99999U 24001A   24inf.000000  .00000000  00000-0  00000-0 0  9990") is None
    assert tle_epoch("1 99999U 24001A   249999999999  .00000000  00000-0  00000-0 0  9990") is None


def test_status_rule_problems_handles_out_of_range_step() -> None:
    from backend.check.checks import status_rule_problems

    status = {
        "norad": 99999,
        "state": "running",
        "stage": "pipeline",
        "step": 99,
        "step_name": "Unknown",
        "message": "",
        "started_at_utc": "2026-12-18T13:00:00Z",
        "finished_at_utc": None,
        "fields_found": 0,
    }
    problems = status_rule_problems(status, 99999)
    assert any("step is 99" in problem for problem in problems)


def test_check_satellite_only_filters_requested_files(copy: Path) -> None:
    results = check_satellite(99999, copy / "data", copy / "results", only={"meta.json"})
    assert [result.path.name for result in results] == ["meta.json"]
    assert results[0].problems == []


def test_command_honors_rosetta_satellites_file(tmp_path: Path) -> None:
    satellites_file = tmp_path / "custom_satellites.json"
    write(satellites_file, "[99999, 99998]")
    shortlist_file = tmp_path / "shortlist.json"
    shutil.copy(EXAMPLES / "data" / "shortlist.json", shortlist_file)
    environment = {
        **os.environ,
        "ROSETTA_DATA_DIR": str(tmp_path),
        "ROSETTA_RESULTS_DIR": str(tmp_path),
        "ROSETTA_SATELLITES_FILE": str(satellites_file),
    }
    done = subprocess.run(
        [sys.executable, "-m", "backend.check", "shortlist"],
        cwd=REPO_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "ok      " in done.stdout
    assert "custom_satellites.json" in done.stdout


def test_decoded_rejects_out_of_range_coords_and_forbidden_null_placeholders(copy: Path) -> None:
    replace_in(DECODED, "51.2,14.8,517.3", "95.2,14.8,517.3")(copy)
    problems = problems_of(check_satellite(99999, copy / "data", copy / "results", only={"decoded.csv"}), "decoded.csv")
    assert any("rx_lat is '95.2'" in p for p in problems)

    replace_in(DECODED, "95.2,14.8,517.3", "51.2,14.8,517.3")(copy)
    replace_in(DECODED, "7412,3705", "NaN,3705")(copy)
    problems = problems_of(check_satellite(99999, copy / "data", copy / "results", only={"decoded.csv"}), "decoded.csv")
    assert any("forbidden placeholder 'NaN'" in p for p in problems)
