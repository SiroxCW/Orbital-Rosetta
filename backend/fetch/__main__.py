"""Data download: the commands `shortlist` and `fetch <norad>`.

Owner: Max. Format of every file this command reads and writes:
contracts/README.md.

Usage, from the repository root:
    uv run python -m backend.fetch shortlist
    uv run python -m backend.fetch 61784
"""

import sys
import time
import urllib.parse

from backend.fetch.client import urllib_transport
from backend.fetch.errors import FetchFailed
from backend.fetch.files import REPO_ROOT
from backend.fetch.run import load_token, run_fetch, run_shortlist

USAGE = "usage: python -m backend.fetch <norad number> | shortlist"


def _hide(token: str, text: str) -> str:
    if token:
        text = text.replace(token, "[token]")
        quoted = urllib.parse.quote(token, safe="")
        if quoted != token:
            text = text.replace(quoted, "[token]")
    return " ".join(text.splitlines())


def main(arguments: list[str]) -> int:
    if len(arguments) != 1:
        print(USAGE, file=sys.stderr)
        return 2
    target = arguments[0]
    if target != "shortlist" and (not target.isascii() or not target.isdigit() or int(target) < 1):
        print(USAGE, file=sys.stderr)
        return 2
    token = ""
    try:
        token = load_token(REPO_ROOT / "config.json")
        started = time.perf_counter()
        if target == "shortlist":
            summary = run_shortlist(token=token, transport=urllib_transport, sleep=time.sleep)
        else:
            summary = run_fetch(norad=int(target), token=token, transport=urllib_transport, sleep=time.sleep)
        elapsed = time.perf_counter() - started
        print(f"{summary} ({elapsed:.0f}s)")
        return 0
    except FetchFailed as error:
        print(_hide(token, str(error)), file=sys.stderr)
        return 1
    except Exception as error:
        print(_hide(token, f"{type(error).__name__}: {error}"), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
