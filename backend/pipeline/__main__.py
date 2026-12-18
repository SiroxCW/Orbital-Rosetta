"""Decoding pipeline: the command `pipeline <norad>`.

Owner: Philipp. Format of every file this command reads and writes:
contracts/README.md.

Usage, from the repository root:
    uv run python -m backend.pipeline <norad>
    uv run python -m backend.pipeline <norad> check
"""

import signal
import sys

from backend.pipeline.run import run

USAGE = "usage: python -m backend.pipeline <norad number> [check]"


def stop_like_ctrl_c(_signal: int, _frame: object) -> None:
    raise KeyboardInterrupt


def main(arguments: list[str]) -> int:
    if not arguments or len(arguments) > 2 or not (arguments[0].isascii() and arguments[0].isdigit()):
        print(USAGE, file=sys.stderr)
        return 2
    if len(arguments) == 2 and arguments[1] != "check":
        print(USAGE, file=sys.stderr)
        return 2
    # `kill` would end Python at once and leave `running` in status.json.
    # Treated like Ctrl-C, the run writes `failed` before it ends.
    signal.signal(signal.SIGTERM, stop_like_ctrl_c)
    return run(int(arguments[0]), check_only=len(arguments) == 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
