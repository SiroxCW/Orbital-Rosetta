"""Decoding pipeline: the command `pipeline <norad>`.

Owner: Philipp. Format of every file this command reads and writes:
contracts/README.md.

Usage, from the repository root:
    uv run python -m backend.pipeline <norad>
    uv run python -m backend.pipeline <norad> check
"""

import sys

from backend.pipeline.run import run

USAGE = "usage: python -m backend.pipeline <norad number> [check]"


def main(arguments: list[str]) -> int:
    if not arguments or len(arguments) > 2 or not (arguments[0].isascii() and arguments[0].isdigit()):
        print(USAGE, file=sys.stderr)
        return 2
    if len(arguments) == 2 and arguments[1] != "check":
        print(USAGE, file=sys.stderr)
        return 2
    return run(int(arguments[0]), check_only=len(arguments) == 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
