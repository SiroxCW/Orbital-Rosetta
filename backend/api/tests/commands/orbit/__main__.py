"""Stand-in for Simon's command. See ../common.py."""

import sys

from backend.api.tests.commands.common import behaviour, copy_example, fail, note_call


def main(arguments: list[str]) -> int:
    note_call("orbit", arguments)
    if behaviour("orbit") == "fail":
        return fail("orbit: no orbit record fits")
    copy_example("data", arguments[0], ["orbit_context.csv"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
