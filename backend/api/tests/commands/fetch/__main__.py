"""Stand-in for Max's command. See ../common.py."""

import shutil
import sys

from backend.api.tests.commands.common import EXAMPLES, behaviour, copy_example, data_dir, fail, note_call


def main(arguments: list[str]) -> int:
    note_call("fetch", arguments)
    if arguments == ["shortlist"]:
        if behaviour("fetch") == "fail":
            return fail("fetch: no answer from SatNOGS")
        shutil.copyfile(EXAMPLES / "data" / "shortlist.json", data_dir() / "shortlist.json")
        return 0
    norad = arguments[0]
    if behaviour("fetch") == "fail":
        print("some earlier line", file=sys.stderr)
        return fail("fetch: no answer from SatNOGS")
    copy_example("data", norad, ["frames.csv", "tle_history.json", "meta.json"])
    if behaviour("fetch") == "break":
        meta = data_dir() / norad / "meta.json"
        text = meta.read_text(encoding="utf-8").replace('"message_count": 7', '"message_count": 8')
        meta.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
