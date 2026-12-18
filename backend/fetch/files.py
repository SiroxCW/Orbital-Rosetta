"""Atomic writes. A reader must never see a half-written contract file."""

import json
import os
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    override = os.environ.get("ROSETTA_DATA_DIR")
    return Path(override) if override else REPO_ROOT / "data"


def json_bytes(value: object) -> bytes:
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def write_bytes(path: Path, payload: bytes) -> None:
    """Write `payload` and then rename it into place. Both names are in `path`'s folder."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_bytes(payload)
    os.replace(temporary, path)
