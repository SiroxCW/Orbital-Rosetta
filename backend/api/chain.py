"""Runs the commands for one satellite in order: download, orbit, pipeline.

The API starts this as a process of its own:
    python -m backend.api.chain <norad> check|decode [<started_at_utc>]

It is not a child of the web server's session, so a deployment in the middle
of a decode stops neither the running command nor the rest of the chain.

What it keeps in results/.runs/ (not a contract folder):
    <norad>.lock   held while this process lives. That is what "a run is
                   already active" means.
    <norad>.json   written by the API at the start, removed here at the end.
                   If it is still there and nobody holds the lock, the run died.
    <norad>.log    everything the commands printed. Never served by the API.
"""

import json
import os
import subprocess
import sys
import threading
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from filelock import FileLock, Timeout

from backend.api.settings import REPO_ROOT, Settings
from backend.api.status import Status, make_status, now_utc, read_status, write_status
from backend.check.checks import FileResult, check_satellite, read_checked_json

USAGE = "usage: python -m backend.api.chain <norad number> check|decode [<started_at_utc>]"
MODES = ("check", "decode")
DATA_FILES = ("frames.csv", "tle_history.json", "meta.json", "orbit_context.csv")
# The keys of config.json that hold tokens: the SatNOGS token (WORK.md,
# section 0) and the key of each model provider the pipeline can use.
SECRET_KEYS = ("satnogs", "grok", "claude")
MAX_REASON_LENGTH = 300
# The web server takes the lock for an instant when it asks whether a run is
# active. A runner that starts in that instant waits instead of giving up.
LOCK_WAIT_SECONDS = 2.0


@dataclass(frozen=True)
class Stage:
    name: str  # as it is written into status.json
    module: str  # the folder of the part in backend/
    noun: str  # for "The <noun> failed"
    message: str  # shown to the user while the command runs
    files: tuple[str, ...]  # the contract files the command must leave behind


DOWNLOAD = Stage(
    "download",
    "fetch",
    "download",
    "Downloading the messages and the orbit history.",
    ("frames.csv", "tle_history.json", "meta.json"),
)
ORBIT = Stage(
    "orbit",
    "orbit",
    "orbit calculation",
    "Calculating where the satellite was for every message.",
    ("orbit_context.csv",),
)
PIPELINE = Stage("pipeline", "pipeline", "pipeline", "Starting the pipeline.", ("status.json",))
# What a finished full run must have written besides status.json.
DECODED_FILES = ("fields.json", "decoded.csv")


@dataclass
class Chain:
    settings: Settings
    norad: int
    mode: str
    started_at_utc: str
    secrets: list[str]
    log: TextIO


# --- files in results/.runs/ -------------------------------------------------


def runs_dir(results_dir: Path) -> Path:
    return results_dir / ".runs"


def record_path(results_dir: Path, norad: int) -> Path:
    return runs_dir(results_dir) / f"{norad}.json"


def log_path(results_dir: Path, name: str) -> Path:
    return runs_dir(results_dir) / f"{name}.log"


def run_lock(results_dir: Path, norad: int) -> FileLock:
    """The system releases this lock when its process ends, however it ends.
    So no crash can leave it behind, and no process number has to be trusted."""
    folder = runs_dir(results_dir)
    folder.mkdir(parents=True, exist_ok=True)
    # preserve_lock_file: no fallback to a lock that is only a file, which a
    # crash would leave behind.
    return FileLock(folder / f"{norad}.lock", preserve_lock_file=True)


def lock_is_held(results_dir: Path, norad: int) -> bool:
    lock_file = runs_dir(results_dir) / f"{norad}.lock"
    # preserve_lock_file=True keeps the file alive for any held lock, so an
    # absent file means nobody holds it and avoids creating .runs/ on reads.
    if not lock_file.exists():
        return False
    lock = run_lock(results_dir, norad)
    try:
        lock.acquire(timeout=0)
    except Timeout:
        return True
    lock.release()
    return False


# --- what has to run ---------------------------------------------------------


def first_stage(settings: Settings, norad: int) -> Stage:
    """The stage a new run starts with, judged only by which files exist. The
    API needs it at once for its answer. The runner looks closer."""
    data = settings.data_dir / str(norad)
    if not all((data / name).is_file() for name in DOWNLOAD.files):
        return DOWNLOAD
    if not all((data / name).is_file() for name in ORBIT.files):
        return ORBIT
    return PIPELINE


def checked_files(chain: Chain, only: set[str] | None = None) -> dict[str, FileResult]:
    results = check_satellite(chain.norad, chain.settings.data_dir, chain.settings.results_dir, only=only)
    return {result.path.name: result for result in results}


def shown(chain: Chain, name: str) -> str:
    folder = "data" if name in DATA_FILES else "results"
    return f"{folder}/{chain.norad}/{name}"


def _first_problem_in(chain: Chain, checks: dict[str, FileResult], names: tuple[str, ...]) -> str | None:
    for name in names:
        problems = checks[name].problems
        if problems is None:
            return f"{shown(chain, name)} is missing"
        if problems:
            return f"{shown(chain, name)} breaks the contract: {problems[0]}"
    return None


def first_problem(chain: Chain, names: tuple[str, ...]) -> str | None:
    """Why the first of these files that is missing or broken cannot be used."""
    checks = checked_files(chain, only=set(names))
    return _first_problem_in(chain, checks, names)


# --- status ------------------------------------------------------------------


def count_fields(settings: Settings, norad: int) -> int:
    path = settings.results_dir / str(norad) / "fields.json"
    if not path.is_file():
        return 0
    fields, problems = read_checked_json(path, "fields.schema.json")
    return 0 if problems else len(fields["fields"])


def running_status(settings: Settings, norad: int, stage: Stage, started_at_utc: str) -> Status:
    return make_status(
        norad,
        "running",
        stage=stage.name,
        message=stage.message,
        started_at_utc=started_at_utc,
        fields_found=count_fields(settings, norad),
    )


def write_failed(chain: Chain, message: str) -> None:
    status = make_status(
        chain.norad,
        "failed",
        message=message,
        started_at_utc=chain.started_at_utc,
        finished_at_utc=now_utc(),
        fields_found=count_fields(chain.settings, chain.norad),
    )
    write_status(chain.settings.results_dir, status)
    note(chain, f"failed: {message}")


# --- running a command -------------------------------------------------------


def read_secrets(config_file: Path) -> list[str]:
    """The tokens, only to keep them out of messages. A command must never
    print one. This is the second line of defence, because the last line of a
    command's error output is shown to everyone who opens the app."""
    if not config_file.is_file():
        return []
    try:
        config = json.loads(config_file.read_text(encoding="utf-8"))
    except ValueError:
        # A config.json that cannot be read is reported by the command that needs it.
        return []
    if not isinstance(config, dict):
        return []
    return [config[key] for key in SECRET_KEYS if isinstance(config.get(key), str) and config[key]]


def hide_secrets(text: str, secrets: list[str]) -> str:
    for secret in sorted(secrets, key=len, reverse=True):
        text = text.replace(secret, "[hidden]")
    return text


def command_environment(settings: Settings) -> dict[str, str]:
    """The folders of this app, for the runner and for every command it starts."""
    return {
        **os.environ,
        "ROSETTA_SATELLITES_FILE": str(settings.satellites_file),
        "ROSETTA_DATA_DIR": str(settings.data_dir),
        "ROSETTA_RESULTS_DIR": str(settings.results_dir),
        "ROSETTA_COMMAND_PACKAGE": settings.command_package,
        # Output reaches the log while the command runs, not when it ends.
        "PYTHONUNBUFFERED": "1",
    }


def note(chain: Chain, text: str) -> None:
    chain.log.write(f"== {now_utc()} {text}\n")
    chain.log.flush()


def run_command(chain: Chain, stage: Stage) -> tuple[int, str]:
    """Runs one command to its end. Gives its exit code and the last line of
    its error output, which is the reason when it failed (contracts/README.md,
    section 3)."""
    arguments = ["-m", f"{chain.settings.command_package}.{stage.module}", str(chain.norad)]
    if stage is PIPELINE and chain.mode == "check":
        arguments.append("check")
    note(chain, f"start: python {' '.join(arguments)}")
    log_lock = threading.Lock()
    last_line = ""

    def forward(stream: TextIO, *, is_stderr: bool) -> None:
        nonlocal last_line
        for line in stream:
            clean = hide_secrets(line, chain.secrets)
            with log_lock:
                chain.log.write(clean)
                chain.log.flush()
            if is_stderr and clean.strip():
                last_line = clean.strip()

    with subprocess.Popen(
        # The same Python that runs the web server, so no uv is needed here.
        [sys.executable, *arguments],
        cwd=REPO_ROOT,
        env=command_environment(chain.settings),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
    ) as process:
        assert process.stdout is not None and process.stderr is not None
        out_thread = threading.Thread(target=forward, args=(process.stdout,), kwargs={"is_stderr": False})
        err_thread = threading.Thread(target=forward, args=(process.stderr,), kwargs={"is_stderr": True})
        out_thread.start()
        err_thread.start()
        try:
            exit_code = process.wait()
        except KeyboardInterrupt:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            raise
        finally:
            out_thread.join()
            err_thread.join()
    note(chain, f"exit code {exit_code}")
    reason = last_line[:MAX_REASON_LENGTH] or f"it ended with exit code {exit_code} and gave no reason"
    return exit_code, reason


def run_data_stage(chain: Chain, stage: Stage) -> bool:
    write_status(chain.settings.results_dir, running_status(chain.settings, chain.norad, stage, chain.started_at_utc))
    exit_code, reason = run_command(chain, stage)
    if exit_code != 0:
        write_failed(chain, f"The {stage.noun} failed: {reason}")
        return False
    # Exit code 0 promises valid files. The next command is not started on a
    # broken one, where it would fail with a far less clear message.
    problem = first_problem(chain, stage.files)
    if problem:
        write_failed(chain, f"The {stage.noun} ended without an error, but {problem}")
        return False
    return True


def run_pipeline(chain: Chain) -> bool:
    # Written before the pipeline starts, so the answer of "decode" says
    # running also when download and orbit had nothing to do. The pipeline
    # replaces it with its first step.
    results_dir = chain.settings.results_dir
    write_status(results_dir, running_status(chain.settings, chain.norad, PIPELINE, chain.started_at_utc))
    exit_code, reason = run_command(chain, PIPELINE)
    status, problem = read_status(results_dir, chain.norad)
    if status is not None and isinstance(status.get("message"), str):
        clean_message = hide_secrets(status["message"], chain.secrets)
        if clean_message != status["message"]:
            status = {**status, "message": clean_message}
            write_status(results_dir, status)
    if exit_code != 0:
        if status is None or status["state"] != "failed":
            write_failed(chain, f"The pipeline failed: {reason}")
        # Otherwise the pipeline wrote its own reason, which is the better one.
        return False
    if status is None:
        write_failed(chain, f"The pipeline ended without an error, but: {problem}")
        return False
    if status["state"] in ("running", "not_checked"):
        write_failed(chain, "The pipeline ended without an error, but it left no final state.")
        return False
    if chain.mode == "decode" and status["state"] == "ready":
        write_failed(chain, "The pipeline ended without an error, but stopped at ready during a full decode.")
        return False
    if chain.mode == "check" and status["state"] == "decoded":
        write_failed(chain, "The pipeline ended without an error, but wrote decoded during a feasibility check.")
        return False
    if status["state"] == "decoded":
        problem = first_problem(chain, DECODED_FILES)
        if problem:
            write_failed(chain, f"The pipeline ended without an error, but {problem}")
            return False
    return status["state"] != "failed"


def run_stages(chain: Chain) -> bool:
    """Starts whatever is still missing, then the pipeline (contracts/README.md, section 5)."""
    initial_checks = checked_files(chain, only=set(DOWNLOAD.files) | set(ORBIT.files))
    downloaded = False
    if _first_problem_in(chain, initial_checks, DOWNLOAD.files) is not None:
        if not run_data_stage(chain, DOWNLOAD):
            return False
        downloaded = True
    # New messages need new orbit rows, also when the old file was valid.
    if downloaded or _first_problem_in(chain, initial_checks, ORBIT.files) is not None:
        if not run_data_stage(chain, ORBIT):
            return False
    return run_pipeline(chain)


def run_chain(
    settings: Settings,
    norad: int,
    mode: str,
    started_at_utc: str,
    secrets: list[str],
    lock_wait_seconds: float = LOCK_WAIT_SECONDS,
) -> int:
    lock = run_lock(settings.results_dir, norad)
    try:
        lock.acquire(timeout=lock_wait_seconds)
    except Timeout:
        print(f"chain: a run for satellite {norad} is already active", file=sys.stderr)
        return 1
    try:
        with log_path(settings.results_dir, str(norad)).open("a", encoding="utf-8") as log:
            chain = Chain(settings, norad, mode, started_at_utc, secrets, log)
            note(chain, f"chain {mode} for satellite {norad}")
            try:
                return 0 if run_stages(chain) else 1
            except KeyboardInterrupt:
                # Ctrl-C on a chain that someone started by hand. The record
                # is removed below, so without this status.json would say
                # `running` forever and nothing would tell that the run ended.
                write_failed(chain, "The run was stopped from outside before it finished.")
                raise
            except Exception as error:
                # The start page must not wait forever for a runner that broke.
                message = hide_secrets(f"The chain runner broke: {type(error).__name__}: {error}", chain.secrets)
                write_failed(chain, message)
                raise
    finally:
        # The record goes first. The other way round there would be a moment
        # with a record and no lock, which reads as "the run died".
        record_path(settings.results_dir, norad).unlink(missing_ok=True)
        lock.release()


def main(arguments: list[str]) -> int:
    if len(arguments) not in (2, 3) or not arguments[0].isascii() or not arguments[0].isdigit():
        print(USAGE, file=sys.stderr)
        return 2
    if arguments[1] not in MODES:
        print(USAGE, file=sys.stderr)
        return 2
    started_at_utc = arguments[2] if len(arguments) == 3 else now_utc()
    secrets = read_secrets(REPO_ROOT / "config.json")
    try:
        return run_chain(Settings.load(), int(arguments[0]), arguments[1], started_at_utc, secrets)
    except Exception:
        sys.stderr.write(hide_secrets(traceback.format_exc(), secrets))
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
