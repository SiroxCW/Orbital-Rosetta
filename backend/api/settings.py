"""Where the API finds its files."""

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def from_environment(variable: str, default: Path) -> Path:
    return Path(os.environ.get(variable) or default)


@dataclass(frozen=True)
class Settings:
    satellites_file: Path
    data_dir: Path
    results_dir: Path
    # Results that were made by hand. One is shown while the app has no
    # finished run of its own for a satellite (contracts/README.md, section 4).
    reference_dir: Path
    frontend_dist: Path
    # The commands of the chain are started as python -m <package>.fetch and
    # so on. The tests put stand-ins here, so they never run another
    # person's code.
    command_package: str = "backend"

    @classmethod
    def load(cls) -> "Settings":
        """The folders of this machine (contracts/README.md, section 2)."""
        return cls(
            # Not part of the contract. It lets a developer browse the
            # example satellite 99999, which is not on the real shortlist.
            satellites_file=from_environment("ROSETTA_SATELLITES_FILE", REPO_ROOT / "satellites.json"),
            data_dir=from_environment("ROSETTA_DATA_DIR", REPO_ROOT / "data"),
            results_dir=from_environment("ROSETTA_RESULTS_DIR", REPO_ROOT / "results"),
            reference_dir=from_environment("ROSETTA_REFERENCE_DIR", REPO_ROOT / "reference"),
            frontend_dist=REPO_ROOT / "frontend" / "dist",
            command_package=os.environ.get("ROSETTA_COMMAND_PACKAGE") or "backend",
        )
