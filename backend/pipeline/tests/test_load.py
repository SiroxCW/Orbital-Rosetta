"""Step 1: load data, reach the model, write status.json and log.md."""

import json
import shutil
import signal
import subprocess
import sys
from pathlib import Path

import pytest

from backend.pipeline.errors import PipelineError
from backend.pipeline.inputs import REPO_ROOT, read_messages
from backend.pipeline.model import Answer
from backend.pipeline.__main__ import stop_like_ctrl_c
from backend.pipeline.run import run
from backend.pipeline.tests.helpers import EXAMPLE_NORAD, EXAMPLES, FixedModel, checked_files, run_contract_check

ACCESS_OK = {"access": "ok"}


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A temporary place with a copy of the example data and an empty results folder."""
    shutil.copytree(EXAMPLES / "data", tmp_path / "data")
    monkeypatch.setenv("ROSETTA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ROSETTA_RESULTS_DIR", str(tmp_path / "results"))
    return tmp_path


def read_status(folder: Path) -> dict:
    return json.loads((folder / "results" / str(EXAMPLE_NORAD) / "status.json").read_text(encoding="utf-8"))


def test_messages_are_linked_to_their_orbit_row_by_row_number(folder: Path) -> None:
    messages = read_messages(EXAMPLE_NORAD)
    assert [message.row for message in messages] == list(range(7))
    assert messages[3].time_quality == "fixed_-2h"
    # The corrected time of orbit_context.csv, not the time in frames.csv.
    assert f"{messages[3].frame_utc:%Y-%m-%d %H:%M:%S}" == "2026-12-11 17:55:03"
    assert [message.time_trusted for message in messages] == [True] * 6 + [False]


def test_run_writes_a_status_that_keeps_the_contract(folder: Path) -> None:
    run(EXAMPLE_NORAD, check_only=True, make_model=lambda: FixedModel([ACCESS_OK]))
    done = run_contract_check(EXAMPLE_NORAD, folder)
    assert done.returncode == 0, done.stdout + done.stderr
    assert checked_files(done)["status.json"] == "ok"


def test_log_says_what_was_loaded_and_which_model_answered(folder: Path) -> None:
    run(EXAMPLE_NORAD, check_only=True, make_model=lambda: FixedModel([ACCESS_OK]))
    log = (folder / "results" / str(EXAMPLE_NORAD) / "log.md").read_text(encoding="utf-8")
    assert "Read 7 messages from 4 stations" in log
    assert "Model provider: test-provider. Model: fixed-test-model. Effort: test-effort." in log
    assert "fixed-test-model is reachable" in log
    assert "CC BY-SA 4.0" in log


def test_start_time_written_by_the_api_is_kept(folder: Path) -> None:
    results = folder / "results" / str(EXAMPLE_NORAD)
    results.mkdir(parents=True)
    shutil.copy(EXAMPLES / "results" / str(EXAMPLE_NORAD) / "status.json", results / "status.json")
    run(EXAMPLE_NORAD, check_only=True, make_model=lambda: FixedModel([ACCESS_OK]))
    assert read_status(folder)["started_at_utc"] == "2026-12-18T13:02:11Z"


def test_missing_orbit_context_ends_in_failed(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (folder / "data" / str(EXAMPLE_NORAD) / "orbit_context.csv").unlink()
    code = run(EXAMPLE_NORAD, check_only=True, make_model=lambda: FixedModel([]))
    status = read_status(folder)
    assert code == 1
    assert status["state"] == "failed"
    assert "orbit_context.csv does not exist" in status["message"]
    assert capsys.readouterr().err.count("\n") == 1
    assert checked_files(run_contract_check(EXAMPLE_NORAD, folder))["status.json"] == "ok"


class UnreachableModel:
    provider = "test-provider"
    name = "unreachable-test-model"
    effort = "test-effort"

    def ask(self, instructions: str, question: str) -> Answer:
        raise PipelineError("The Grok API answered with HTTP 401.")


def test_model_that_cannot_be_reached_ends_in_failed(folder: Path) -> None:
    code = run(EXAMPLE_NORAD, check_only=True, make_model=UnreachableModel)
    status = read_status(folder)
    assert code == 1
    assert status["state"] == "failed"
    assert "HTTP 401" in status["message"]


class InterruptedModel:
    provider = "test-provider"
    name = "interrupted-test-model"
    effort = "test-effort"

    def ask(self, instructions: str, question: str) -> Answer:
        raise KeyboardInterrupt


def test_run_that_is_stopped_from_outside_does_not_leave_running_behind(folder: Path) -> None:
    code = run(EXAMPLE_NORAD, check_only=True, make_model=InterruptedModel)
    status = read_status(folder)
    assert code == 1
    assert (status["state"], status["stage"]) == ("failed", None)
    assert "stopped from outside" in status["message"]
    assert checked_files(run_contract_check(EXAMPLE_NORAD, folder))["status.json"] == "ok"


def test_stop_signal_is_treated_like_ctrl_c() -> None:
    before = signal.signal(signal.SIGTERM, stop_like_ctrl_c)
    try:
        with pytest.raises(KeyboardInterrupt):
            signal.raise_signal(signal.SIGTERM)
    finally:
        signal.signal(signal.SIGTERM, before)


def test_command_rejects_wrong_arguments() -> None:
    for arguments in ([], ["abc"], ["99999", "full"], ["99999", "check", "more"]):
        done = subprocess.run(
            [sys.executable, "-m", "backend.pipeline", *arguments],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert done.returncode == 2, arguments
        assert done.stderr.startswith("usage:")


def test_pipeline_code_and_prompts_name_no_satellite() -> None:
    # The pipeline has to find positions, lengths and names in the data at runtime. This catches
    # only the plainest slip: the name or number of the satellite the pipeline was developed on.
    folder = Path(__file__).resolve().parents[1]
    for path in folder.glob("*.py"):
        text = path.read_text(encoding="utf-8").lower()
        assert "samsat" not in text and "61784" not in text, path.name
