"""Status objects: the content of results/<norad>/status.json and of the
status answers of the API (contracts/README.md, section 4)."""

import json
import os
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.check.checks import read_checked_json, schema_problems, status_rule_problems

Status = dict[str, Any]


def now_utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_status(
    norad: int,
    state: str,
    *,
    stage: str | None = None,
    message: str = "",
    started_at_utc: str | None = None,
    finished_at_utc: str | None = None,
    fields_found: int = 0,
) -> Status:
    return {
        "norad": norad,
        "state": state,
        "stage": stage,
        # Steps exist only inside the pipeline, which writes them itself.
        "step": None,
        "step_name": None,
        "message": message,
        "started_at_utc": started_at_utc,
        "finished_at_utc": finished_at_utc,
        "fields_found": fields_found,
    }


def status_path(results_dir: Path, norad: int) -> Path:
    return results_dir / str(norad) / "status.json"


def write_in_one_step(path: Path, text: str) -> None:
    """A reader never sees a half-written file (contracts/README.md, section 2)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        # newline: Python on Windows would write "\r\n", the contract allows only "\n".
        temporary.write_text(text, encoding="utf-8", newline="\n")
        for attempt in range(5):
            try:
                os.replace(temporary, path)
                break
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.01)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def write_status(results_dir: Path, status: Status) -> None:
    problems = schema_problems(status, "status.schema.json") or status_rule_problems(status, status["norad"])
    if problems:
        raise ValueError(f"This status breaks the contract and was not written: {problems[0]}")
    write_in_one_step(status_path(results_dir, status["norad"]), json.dumps(status, indent=2) + "\n")


def read_status(results_dir: Path, norad: int) -> tuple[Status | None, str | None]:
    """What status.json says, or the reason why it cannot be used. No file means not_checked."""
    path = status_path(results_dir, norad)
    if not path.is_file():
        return make_status(norad, "not_checked"), None
    status, problems = read_checked_json(path, "status.schema.json")
    problems = problems or status_rule_problems(status, norad)
    if problems:
        return None, f"The file results/{norad}/status.json breaks the contract: {problems[0]}"
    return status, None
