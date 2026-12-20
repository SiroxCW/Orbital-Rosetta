"""Atomic writes. A reader must never see a half-written contract file."""

import json
import os
import tempfile
from pathlib import Path

from backend.fetch.errors import FetchFailed


REPO_ROOT = Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    override = os.environ.get("ROSETTA_DATA_DIR")
    return Path(override) if override else REPO_ROOT / "data"


def json_bytes(value: object) -> bytes:
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def write_bytes(path: Path, payload: bytes) -> None:
    """Write `payload` and then rename it into place. Both names are in `path`'s folder."""
    tmp_path: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)
            tmp_file.write(payload)
        os.replace(tmp_path, path)
    except OSError as error:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise FetchFailed(f"could not write {path.name}: {error}") from error
    except BaseException:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise
