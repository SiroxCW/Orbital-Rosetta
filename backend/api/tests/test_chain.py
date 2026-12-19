"""The chain: POST .../check and .../decode, and the process that runs the
commands in order (contracts/README.md, sections 3 to 5).

The commands are the stand-ins in commands/. They copy the example files.
"""

import json
import os
import shutil
import signal
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api.chain import (
    hide_secrets,
    lock_is_held,
    log_path,
    main,
    read_secrets,
    record_path,
    run_chain,
    run_lock,
)
from backend.api.main import create_app
from backend.api.runs import Runs, start_shortlist_if_needed
from backend.api.settings import Settings
from backend.api.status import make_status, read_status, write_status
from backend.api.tests.conftest import put_reference, write
from backend.check.checks import check_satellite, schema_problems

NORAD = 99999
STARTED = "2026-12-18T13:02:11Z"
ALL_COMMANDS = ["fetch", "orbit", "pipeline"]


@pytest.fixture
def nothing_on_disk(settings: Settings) -> None:
    shutil.rmtree(settings.data_dir / str(NORAD))
    shutil.rmtree(settings.results_dir / str(NORAD))


def run(settings: Settings, mode: str = "decode", secrets: list[str] | None = None) -> int:
    return run_chain(settings, NORAD, mode, STARTED, secrets or [])


def calls(settings: Settings) -> list[str]:
    """The commands that ran, in order, each with the status it found."""
    log = settings.data_dir / "calls.log"
    return log.read_text(encoding="utf-8").splitlines() if log.is_file() else []


def commands(settings: Settings) -> list[str]:
    return [call.split()[0] for call in calls(settings)]


def status_on_disk(settings: Settings) -> dict[str, Any]:
    status, problem = read_status(settings.results_dir, NORAD)
    assert status is not None, problem
    return status


def assert_failed(settings: Settings, message: str) -> None:
    status = status_on_disk(settings)
    assert (status["state"], status["message"]) == ("failed", message)
    assert status["stage"] is None
    assert status["started_at_utc"] == STARTED
    assert status["finished_at_utc"] is not None


def assert_contract_is_kept(settings: Settings) -> None:
    """Whatever the chain left on disk passes the contract check."""
    results = check_satellite(NORAD, settings.data_dir, settings.results_dir)
    assert {result.path.name: result.problems for result in results if result.failed} == {}


# --- what runs ---------------------------------------------------------------


@pytest.mark.usefixtures("nothing_on_disk")
def test_decode_on_nothing_runs_all_three_commands(settings: Settings) -> None:
    assert run(settings) == 0
    assert calls(settings) == [
        "fetch 99999 [running/download/None]",
        "orbit 99999 [running/orbit/None]",
        "pipeline 99999 [running/pipeline/None]",
    ]
    status = status_on_disk(settings)
    assert (status["state"], status["fields_found"]) == ("decoded", 5)
    # The stand-in keeps the start time, as the real pipeline is meant to.
    assert status["started_at_utc"] == STARTED
    assert_contract_is_kept(settings)


@pytest.mark.usefixtures("nothing_on_disk")
def test_check_stops_after_the_feasibility_check(settings: Settings) -> None:
    assert run(settings, "check") == 0
    assert calls(settings)[-1] == "pipeline 99999 check [running/pipeline/None]"
    assert status_on_disk(settings)["state"] == "ready"
    assert_contract_is_kept(settings)


def test_commands_whose_files_are_valid_are_skipped(settings: Settings) -> None:
    assert run(settings) == 0
    assert commands(settings) == ["pipeline"]


def test_missing_orbit_file_runs_orbit_but_not_the_download(settings: Settings) -> None:
    (settings.data_dir / str(NORAD) / "orbit_context.csv").unlink()
    assert run(settings) == 0
    assert commands(settings) == ["orbit", "pipeline"]


def test_broken_data_file_counts_as_missing(settings: Settings) -> None:
    write(settings.data_dir / str(NORAD) / "meta.json", "{}")
    assert run(settings) == 0
    # The orbit file was valid, but it belongs to the messages before the download.
    assert commands(settings) == ALL_COMMANDS
    assert_contract_is_kept(settings)


# --- what goes wrong ---------------------------------------------------------


@pytest.mark.usefixtures("nothing_on_disk")
def test_failing_download_ends_the_run(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_FETCH", "fail")
    assert run(settings) == 1
    assert commands(settings) == ["fetch"]
    assert_failed(settings, "The download failed: fetch: no answer from SatNOGS")
    assert_contract_is_kept(settings)


@pytest.mark.usefixtures("nothing_on_disk")
def test_failing_orbit_ends_the_run(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_ORBIT", "fail")
    assert run(settings) == 1
    assert commands(settings) == ["fetch", "orbit"]
    assert_failed(settings, "The orbit calculation failed: orbit: no orbit record fits")


def test_failing_pipeline_is_reported_with_its_last_error_line(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_PIPELINE", "fail")
    assert run(settings) == 1
    assert_failed(settings, "The pipeline failed: pipeline: the model did not answer")


def test_command_that_fails_without_a_word(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_PIPELINE", "silent")
    assert run(settings) == 1
    assert_failed(settings, "The pipeline failed: it ended with exit code 3 and gave no reason")


def test_reason_the_pipeline_wrote_itself_is_kept(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_PIPELINE", "fail_with_status")
    assert run(settings) == 1
    assert status_on_disk(settings)["message"] == "The model gave no usable answer."


@pytest.mark.usefixtures("nothing_on_disk")
def test_exit_code_0_with_a_broken_file_ends_the_run(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_FETCH", "break")
    assert run(settings) == 1
    assert commands(settings) == ["fetch"]
    assert_failed(
        settings,
        "The download ended without an error, but data/99999/meta.json breaks the contract: "
        "message_count is 8, frames.csv has 7 rows",
    )


def test_pipeline_that_ends_without_a_final_state(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_PIPELINE", "forget")
    assert run(settings) == 1
    assert_failed(settings, "The pipeline ended without an error, but it left no final state.")


def test_decoded_without_the_result_files(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    shutil.rmtree(settings.results_dir / str(NORAD))
    monkeypatch.setenv("FAKE_PIPELINE", "no_files")
    assert run(settings) == 1
    assert_failed(settings, "The pipeline ended without an error, but results/99999/fields.json is missing")


def test_token_in_an_error_line_does_not_reach_the_status(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_PIPELINE", "secret")
    assert run(settings, secrets=["sk-test-123456"]) == 1
    assert_failed(settings, "The pipeline failed: pipeline: the key [hidden] was rejected")
    assert "sk-test-123456" not in log_path(settings.results_dir, str(NORAD)).read_text(encoding="utf-8")


def test_chain_stopped_with_ctrl_c_does_not_leave_running_behind(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupted(_chain: object) -> bool:
        raise KeyboardInterrupt

    monkeypatch.setattr("backend.api.chain.run_stages", interrupted)
    write_status(settings.results_dir, make_status(NORAD, "running", stage="pipeline", started_at_utc=STARTED))
    with pytest.raises(KeyboardInterrupt):
        run(settings)
    assert_failed(settings, "The run was stopped from outside before it finished.")
    assert not lock_is_held(settings.results_dir, NORAD)
    assert_contract_is_kept(settings)


def test_tokens_are_read_from_config_json(tmp_path: Path) -> None:
    config = tmp_path / "config.json"
    assert read_secrets(config) == []
    write(config, json.dumps({"satnogs": "token-a", "grok": "token-b", "grok_model": "some-model"}))
    assert read_secrets(config) == ["token-a", "token-b"]
    # The key of the second model provider is a token too.
    write(config, json.dumps({"provider": "claude", "claude": "token-c", "claude_model": "some-model"}))
    assert read_secrets(config) == ["token-c"]
    assert hide_secrets("a token-a b token-b some-model", ["token-a", "token-b"]) == "a [hidden] b [hidden] some-model"


# --- one run at a time -------------------------------------------------------


def test_second_runner_for_the_same_satellite_does_nothing(settings: Settings) -> None:
    before = status_on_disk(settings)
    with run_lock(settings.results_dir, NORAD):
        assert lock_is_held(settings.results_dir, NORAD)
        assert run_chain(settings, NORAD, "decode", STARTED, [], lock_wait_seconds=0.1) == 1
    assert not lock_is_held(settings.results_dir, NORAD)
    assert calls(settings) == []
    assert status_on_disk(settings) == before


def test_runner_removes_its_record_and_frees_the_lock(settings: Settings) -> None:
    write(record_path(settings.results_dir, NORAD), "{}")
    assert run(settings) == 0
    assert not record_path(settings.results_dir, NORAD).exists()
    assert not lock_is_held(settings.results_dir, NORAD)


@pytest.mark.parametrize("arguments", [[], ["99999"], ["abc", "decode"], ["99999", "explode"], ["1", "check", "x", "y"]])
def test_runner_rejects_wrong_arguments(arguments: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(arguments) == 2
    assert "usage" in capsys.readouterr().err


# --- through the API ---------------------------------------------------------


def wait_until(condition: Callable[[], bool], seconds: float = 20) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "waited too long"
        time.sleep(0.02)


@pytest.fixture
def app(settings: Settings) -> Iterator[FastAPI]:
    app = create_app(settings)
    yield app
    # No test leaves a process behind, also when it failed half way.
    write(settings.data_dir / "go", "")
    wait_until(lambda: not app.state.runs.is_active(NORAD))


@pytest.fixture
def api(app: FastAPI) -> TestClient:
    return TestClient(app)


def post(api: TestClient, call: str, expected_code: int) -> dict[str, Any]:
    answer = api.post(f"/api/satellites/{NORAD}/{call}")
    assert answer.status_code == expected_code
    assert schema_problems(answer.json(), "status.schema.json") == []
    return answer.json()


def wait_for_the_end(app: FastAPI) -> None:
    wait_until(lambda: not app.state.runs.is_active(NORAD))


@pytest.mark.usefixtures("nothing_on_disk")
def test_decode_answers_at_once_and_ends_decoded(settings: Settings, app: FastAPI, api: TestClient) -> None:
    started = post(api, "decode", 202)
    assert (started["state"], started["stage"], started["step"]) == ("running", "download", None)
    wait_for_the_end(app)
    assert commands(settings) == ALL_COMMANDS
    status = api.get(f"/api/satellites/{NORAD}/status").json()
    assert status["state"] == "decoded"
    assert status["started_at_utc"] == started["started_at_utc"]
    entry = api.get("/api/satellites").json()["satellites"][0]
    assert (entry["state"], entry["result"]["field_count"]) == ("decoded", 5)
    assert_contract_is_kept(settings)


def test_decode_on_a_reference_result_runs_the_real_chain(settings: Settings, app: FastAPI, api: TestClient) -> None:
    put_reference(settings)
    assert api.get("/api/satellites").json()["satellites"][0]["result"]["source"] == "reference"
    started = post(api, "decode", 202)
    assert started["state"] == "running"
    # While the run goes on, the result made by hand stays below its status.
    during = api.get(f"/api/satellites/{NORAD}/detail").json()
    assert (during["status"]["state"], during["satellite"]["result"]["source"]) == ("running", "reference")
    wait_for_the_end(app)
    entry = api.get("/api/satellites").json()["satellites"][0]
    assert (entry["state"], entry["result"]["source"]) == ("decoded", "pipeline")


@pytest.mark.usefixtures("nothing_on_disk")
def test_check_ends_ready(settings: Settings, app: FastAPI, api: TestClient) -> None:
    post(api, "check", 202)
    wait_for_the_end(app)
    assert calls(settings)[-1].startswith("pipeline 99999 check")
    assert api.get(f"/api/satellites/{NORAD}/status").json()["state"] == "ready"


def test_decode_says_running_when_only_the_pipeline_has_to_run(settings: Settings, api: TestClient) -> None:
    # Without this state the start page would show the button again and stop asking.
    write_status(settings.results_dir, make_status(NORAD, "ready"))
    started = post(api, "decode", 202)
    assert (started["state"], started["stage"], started["step"], started["step_name"]) == (
        "running",
        "pipeline",
        None,
        None,
    )
    assert started["message"] == "Starting the pipeline."


def test_no_second_run_while_one_is_active(
    settings: Settings, app: FastAPI, api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_PIPELINE", "slow")
    post(api, "decode", 202)
    assert post(api, "decode", 200)["state"] == "running"
    assert post(api, "check", 200)["state"] == "running"
    wait_until(lambda: commands(settings) == ["pipeline"])
    # A web server that was restarted knows the run only by its lock.
    assert Runs(settings).is_active(NORAD)
    write(settings.data_dir / "go", "")
    wait_for_the_end(app)
    assert commands(settings) == ["pipeline"]
    assert post(api, "decode", 202)["state"] == "running"


@pytest.mark.parametrize("call", ["check", "decode"])
def test_start_for_a_satellite_that_is_not_on_the_shortlist(api: TestClient, call: str) -> None:
    answer = api.post(f"/api/satellites/12345/{call}")
    assert answer.status_code == 404
    assert answer.json() == {"error": "Satellite 12345 is not on the shortlist."}


@pytest.mark.skipif(not hasattr(os, "killpg"), reason="needs process groups")
def test_killed_run_is_reported_as_failed_and_can_be_started_again(
    settings: Settings, app: FastAPI, api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_PIPELINE", "slow")
    post(api, "decode", 202)
    wait_until(lambda: commands(settings) == ["pipeline"])
    runner = app.state.runs._started[NORAD]
    # The runner leads its own session, which is what keeps it alive when the
    # web server is stopped.
    assert os.getsid(runner.pid) == runner.pid != os.getsid(0)
    os.killpg(runner.pid, signal.SIGKILL)
    wait_for_the_end(app)

    status = api.get(f"/api/satellites/{NORAD}/status").json()
    assert (status["state"], status["message"]) == ("failed", "The run stopped before it finished. Start it again.")
    assert api.get("/api/satellites").json()["satellites"][0]["state"] == "failed"

    monkeypatch.setenv("FAKE_PIPELINE", "ok")
    post(api, "decode", 202)
    wait_for_the_end(app)
    assert api.get(f"/api/satellites/{NORAD}/status").json()["state"] == "decoded"


def test_running_status_of_a_run_the_api_did_not_start_is_shown_as_it_is(settings: Settings, api: TestClient) -> None:
    # Someone runs the pipeline by hand in a terminal. The example status is such a case.
    assert not record_path(settings.results_dir, NORAD).exists()
    assert api.get(f"/api/satellites/{NORAD}/status").json()["state"] == "running"


# --- the shortlist file at startup -------------------------------------------


def test_missing_shortlist_file_is_fetched_at_startup(settings: Settings) -> None:
    shortlist = settings.data_dir / "shortlist.json"
    shortlist.unlink()
    with TestClient(create_app(settings)):
        wait_until(shortlist.is_file)
    assert calls(settings) == ["fetch shortlist [no status]"]


def test_shortlist_file_for_other_satellites_is_fetched_again(settings: Settings) -> None:
    write(settings.satellites_file, "[99999]")
    start_shortlist_if_needed(settings)
    wait_until(lambda: calls(settings) == ["fetch shortlist [no status]"])


def test_shortlist_file_that_fits_is_left_alone(settings: Settings) -> None:
    with TestClient(create_app(settings)) as api:
        assert api.get("/").status_code == 200
    time.sleep(0.3)
    assert calls(settings) == []


def test_app_starts_when_the_shortlist_command_cannot_be_started(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_arguments: object) -> None:
        raise OSError("no more processes")

    (settings.data_dir / "shortlist.json").unlink()
    monkeypatch.setattr("backend.api.runs.start_detached", refuse)
    with TestClient(create_app(settings)) as api:
        assert api.get("/api/satellites").status_code == 200


def test_app_starts_when_the_shortlist_command_fails(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_FETCH", "fail")
    (settings.data_dir / "shortlist.json").unlink()
    with TestClient(create_app(settings)) as api:
        wait_until(lambda: calls(settings) == ["fetch shortlist [no status]"])
        assert api.get("/api/satellites").json()["satellites"][0]["name"] == "Example-Sat"


def test_secret_on_stdout_and_runner_exception_are_redacted(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    from backend.api.chain import Chain, run_command

    secret = "sk-stdout-secret-999"
    log_file = log_path(settings.results_dir, str(NORAD))
    log_file.parent.mkdir(parents=True, exist_ok=True)
    with log_file.open("a", encoding="utf-8") as log:
        from backend.api.chain import PIPELINE

        chain = Chain(settings, NORAD, "decode", STARTED, [secret], log)
        monkeypatch.setattr(
            "backend.api.chain.subprocess.Popen",
            lambda *args, **kwargs: _FakePopen(stdout_lines=[f"leak {secret}\n"], stderr_lines=[f"err {secret}\n"]),
        )
        exit_code, reason = run_command(chain, PIPELINE)
    assert exit_code == 1
    assert secret not in reason
    assert "[hidden]" in reason
    assert secret not in log_file.read_text(encoding="utf-8")

    def boom(_chain: object) -> bool:
        raise RuntimeError(f"broke with {secret}")

    monkeypatch.setattr("backend.api.chain.run_stages", boom)
    with pytest.raises(RuntimeError):
        run(settings, secrets=[secret])
    status_message = status_on_disk(settings)["message"]
    assert secret not in status_message
    assert "[hidden]" in status_message


class _FakePopen:
    def __init__(self, stdout_lines: list[str], stderr_lines: list[str], exit_code: int = 1) -> None:
        import io

        self.stdout = io.StringIO("".join(stdout_lines))
        self.stderr = io.StringIO("".join(stderr_lines))
        self._exit_code = exit_code

    def __enter__(self) -> "_FakePopen":
        return self

    def __exit__(self, *_args: object) -> None:
        self.stdout.close()
        self.stderr.close()

    def wait(self, timeout: float | None = None) -> int:
        return self._exit_code

    def terminate(self) -> None:
        pass

    def kill(self) -> None:
        pass


def test_lock_is_held_does_not_create_runs_dir(tmp_path: Path) -> None:
    empty_results = tmp_path / "results"
    assert not lock_is_held(empty_results, NORAD)
    assert not (empty_results / ".runs").exists()


def test_runs_start_cleans_up_on_oserror(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.api.errors import ApiError

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise OSError("cannot spawn")

    monkeypatch.setattr("backend.api.runs.start_detached", refuse)
    runs = Runs(settings)
    with pytest.raises(ApiError) as exc_info:
        runs.start(NORAD, "decode")
    assert exc_info.value.status_code == 500
    assert not record_path(settings.results_dir, NORAD).exists()
    assert status_on_disk(settings)["state"] == "failed"


def test_runs_died_checks_active_before_record(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    runs = Runs(settings)
    record = record_path(settings.results_dir, NORAD)
    write(record, "{}")

    def active_and_remove(norad: int) -> bool:
        # Simulates chain.py removing the record right before releasing the lock.
        record.unlink(missing_ok=True)
        return True

    monkeypatch.setattr(runs, "is_active", active_and_remove)
    assert runs.died(NORAD) is False
