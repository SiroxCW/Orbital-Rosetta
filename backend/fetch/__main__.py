"""Data download: the commands `shortlist` and `fetch <norad>`.

Owner: Max. Format of every file this command reads and writes:
contracts/README.md.

Usage, from the repository root:
    uv run python -m backend.fetch shortlist
    uv run python -m backend.fetch 61784
"""

import sys


def main() -> int:
    # Not exit code 0: that would tell the API that the files were written.
    print("fetch: not built yet", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
