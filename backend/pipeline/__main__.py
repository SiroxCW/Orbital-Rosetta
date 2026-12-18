"""Decoding pipeline: the command `pipeline <norad>`.

Owner: Philipp. Format of every file this command reads and writes:
contracts/README.md.

Usage, from the repository root:
    uv run python -m backend.pipeline 61784
    uv run python -m backend.pipeline 61784 check
"""

import sys


def main() -> int:
    # Not exit code 0: that would tell the API that the files were written.
    print("pipeline: not built yet", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
