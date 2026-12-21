"""The contract check command (contracts/README.md, section 6).

Usage, from the repository root:
    uv run python -m backend.check 61784        data/61784/ and results/61784/
    uv run python -m backend.check shortlist    satellites.json and data/shortlist.json

Files that are not there are listed and skipped. Exit code 0 means that
every file that is there keeps the contract.
"""

import os
import sys
from pathlib import Path

from backend.check.checks import REPO_ROOT, FileResult, check_satellite, check_shortlist

USAGE = "usage: python -m backend.check <norad number> | shortlist"
MAX_PROBLEMS_SHOWN = 10


def folder_from_environment(variable: str, default: Path) -> Path:
    return Path(os.environ.get(variable) or default)


def shown(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(Path.cwd()))
    except ValueError:
        return str(path)


def report(results: list[FileResult]) -> int:
    """Prints one line per file and returns the exit code."""
    for result in results:
        if result.problems is None:
            print(f"absent  {shown(result.path)}")
        elif not result.problems:
            print(f"ok      {shown(result.path)}")
        else:
            print(f"FAIL    {shown(result.path)}")
            for problem in result.problems[:MAX_PROBLEMS_SHOWN]:
                print(f"          {problem}")
            if len(result.problems) > MAX_PROBLEMS_SHOWN:
                print(f"          ... and {len(result.problems) - MAX_PROBLEMS_SHOWN} more")
    failed = [shown(result.path) for result in results if result.failed]
    if failed:
        print(f"check failed: {', '.join(failed)}", file=sys.stderr)
        return 1
    if all(result.problems is None for result in results):
        print("check failed: none of these files exists, so nothing was checked", file=sys.stderr)
        return 1
    return 0


def main(arguments: list[str]) -> int:
    if len(arguments) != 1:
        print(USAGE, file=sys.stderr)
        return 2
    data_dir = folder_from_environment("ROSETTA_DATA_DIR", REPO_ROOT / "data")
    results_dir = folder_from_environment("ROSETTA_RESULTS_DIR", REPO_ROOT / "results")
    target = arguments[0]
    if target == "shortlist":
        satellites_file = folder_from_environment("ROSETTA_SATELLITES_FILE", REPO_ROOT / "satellites.json")
        return report(check_shortlist(satellites_file, data_dir / "shortlist.json"))
    if not target.isascii() or not target.isdigit():
        print(USAGE, file=sys.stderr)
        return 2
    return report(check_satellite(int(target), data_dir, results_dir))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
