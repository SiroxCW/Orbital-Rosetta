"""Stand-in for Philipp's command. See ../common.py."""

import sys
import time

from backend.api.status import make_status, now_utc, write_status
from backend.api.tests.commands.common import (
    behaviour,
    copy_example,
    data_dir,
    fail,
    note_call,
    results_dir,
    status_on_disk,
)

# How long the slow stand-in waits for the file "go" in the data folder.
SLOW_SECONDS = 20


def write_final(norad: str, state: str, message: str = "", fields_found: int = 0) -> None:
    before = status_on_disk(norad)
    started = before["started_at_utc"] if before else now_utc()
    status = make_status(
        int(norad), state, message=message, started_at_utc=started, finished_at_utc=now_utc(), fields_found=fields_found
    )
    write_status(results_dir(), status)


def main(arguments: list[str]) -> int:
    note_call("pipeline", arguments)
    norad, what = arguments[0], behaviour("pipeline")
    if what == "fail":
        return fail("pipeline: the model did not answer", exit_code=3)
    if what == "silent":
        return 3
    if what == "secret":
        return fail("pipeline: the key sk-test-123456 was rejected")
    if what == "fail_with_status":
        write_final(norad, "failed", "The model gave no usable answer.")
        return fail("pipeline: the model gave no usable answer")
    if what == "forget":
        return 0
    if what == "no_files":
        write_final(norad, "decoded")
        return 0
    if what == "slow":
        deadline = time.monotonic() + SLOW_SECONDS
        while not (data_dir() / "go").exists() and time.monotonic() < deadline:
            time.sleep(0.05)
    if arguments[1:] == ["check"]:
        write_final(norad, "ready")
        return 0
    copy_example("results", norad, ["fields.json", "decoded.csv"])
    write_final(norad, "decoded", fields_found=5)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
