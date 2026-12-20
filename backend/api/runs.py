"""The web server's side of the chains: starting them and knowing which run."""

import contextlib
import json
import logging
import os
import subprocess
import sys
import threading
from pathlib import Path

from backend.api.chain import (
    command_environment,
    first_stage,
    lock_is_held,
    log_path,
    record_path,
    running_status,
)
from backend.api.errors import ApiError
from backend.api.settings import REPO_ROOT, Settings
from backend.api.status import Status, now_utc, write_in_one_step, write_status
from backend.check.checks import check_shortlist

logger = logging.getLogger("uvicorn.error")


def start_detached(module_and_arguments: list[str], settings: Settings, log: Path) -> subprocess.Popen[bytes]:
    """Starts a Python module of this repository that outlives the web server."""
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as output:
        return subprocess.Popen(
            [sys.executable, "-m", *module_and_arguments],
            cwd=REPO_ROOT,
            env=command_environment(settings),
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=output,
            # Its own session: what stops the web server does not reach it.
            start_new_session=True,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
        )


class Runs:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._mutex = threading.RLock()
        # Runners this process started. A new runner needs a moment until it
        # holds its lock. Until then only this tells that it exists.
        self._started: dict[int, subprocess.Popen[bytes]] = {}

    def is_active(self, norad: int) -> bool:
        with self._mutex:
            process = self._started.get(norad)
            if process is not None:
                if process.poll() is None:
                    return True
                self._started.pop(norad, None)
            return lock_is_held(self._settings.results_dir, norad)

    def died(self, norad: int) -> bool:
        """A run was started here and ended without removing its record: it
        was killed, or the machine went down."""
        # Check activity before the record file: chain.py removes the record
        # before releasing its lock, so checking in reverse can report a clean
        # completion as a crash.
        if self.is_active(norad):
            return False
        return record_path(self._settings.results_dir, norad).is_file()

    def start(self, norad: int, mode: str) -> Status | None:
        """Starts the chain for one satellite and gives the status it starts
        with. None when a run for that satellite is already active."""
        settings = self._settings
        with self._mutex:
            if self.is_active(norad):
                return None
            started_at_utc = now_utc()
            record = {"norad": norad, "mode": mode, "started_at_utc": started_at_utc}
            write_in_one_step(record_path(settings.results_dir, norad), json.dumps(record) + "\n")
            status = running_status(settings, norad, first_stage(settings, norad), started_at_utc)
            write_status(settings.results_dir, status)
            arguments = ["backend.api.chain", str(norad), mode, started_at_utc]
            try:
                process = start_detached(arguments, settings, log_path(settings.results_dir, str(norad)))
                self._started[norad] = process
                threading.Thread(target=process.wait, daemon=True).start()
            except OSError as error:
                record_path(settings.results_dir, norad).unlink(missing_ok=True)
                failed = {
                    **status,
                    "state": "failed",
                    "stage": None,
                    "message": f"The run could not be started: {error}",
                    "finished_at_utc": now_utc(),
                }
                with contextlib.suppress(OSError):
                    write_status(settings.results_dir, failed)
                raise ApiError(500, f"The run could not be started: {error}") from error
            return status


def start_shortlist_if_needed(settings: Settings) -> None:
    """data/shortlist.json gives the start page its names and its dots. On the
    test instance nobody runs the shortlist command by hand, so the web
    server starts it when the file is missing or does not fit satellites.json.

    It runs in the background and this never raises: the app has to start
    without the file too."""
    try:
        results = check_shortlist(settings.satellites_file, settings.data_dir / "shortlist.json")
        if all(result.problems == [] for result in results):
            return
        arguments = [f"{settings.command_package}.fetch", "shortlist"]
        process = start_detached(arguments, settings, log_path(settings.results_dir, "shortlist"))
        # Nobody waits for the result, but an ended process has to be collected.
        threading.Thread(target=process.wait, daemon=True).start()
    except Exception:
        logger.exception("The shortlist command could not be started. The start page shows no names and no dots.")
