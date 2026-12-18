"""Stand-ins for the commands of the other parts, for the tests of the chain.

The tests must not run another person's code and must not use the network.
Each stand-in copies the files of contracts/examples/ into place, as the
real command would write them. That only fits the example satellite 99999.

The environment variable FAKE_<COMMAND> picks what a stand-in does, for
example FAKE_FETCH=fail. Every call is noted in <data folder>/calls.log,
together with the status at that moment.
"""

import json
import os
import shutil
import sys
from pathlib import Path

EXAMPLES = Path(__file__).resolve().parents[4] / "contracts" / "examples"
EXAMPLE_NORAD = "99999"


def data_dir() -> Path:
    return Path(os.environ["ROSETTA_DATA_DIR"])


def results_dir() -> Path:
    return Path(os.environ["ROSETTA_RESULTS_DIR"])


def behaviour(command: str) -> str:
    return os.environ.get(f"FAKE_{command.upper()}", "ok")


def status_on_disk(norad: str) -> dict[str, object] | None:
    path = results_dir() / norad / "status.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def note_call(command: str, arguments: list[str]) -> None:
    status = status_on_disk(arguments[0]) if arguments[0].isdigit() else None
    seen = f"{status['state']}/{status['stage']}/{status['step']}" if status else "no status"
    data_dir().mkdir(parents=True, exist_ok=True)
    with (data_dir() / "calls.log").open("a", encoding="utf-8") as log:
        log.write(f"{command} {' '.join(arguments)} [{seen}]\n")


def copy_example(folder: str, norad: str, names: list[str]) -> None:
    target = (data_dir() if folder == "data" else results_dir()) / norad
    target.mkdir(parents=True, exist_ok=True)
    for name in names:
        shutil.copyfile(EXAMPLES / folder / EXAMPLE_NORAD / name, target / name)


def fail(message: str, exit_code: int = 1) -> int:
    print(message, file=sys.stderr)
    return exit_code
