"""Writes the files in results/<norad>/.

Formats: contracts/README.md, section 4. Every file is written in one step,
so a reader never sees half of it.
"""

import csv
import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.pipeline.inputs import REPO_ROOT

STEP_NAMES = {
    1: "Load data",
    2: "Check feasibility",
    3: "Sort messages",
    4: "Match against physics",
    5: "Write outputs",
    6: "Test decoder",
}
DATA_CREDIT = "Satellite data: SatNOGS, licensed CC BY-SA 4.0."


def results_folder(norad: int) -> Path:
    return Path(os.environ.get("ROSETTA_RESULTS_DIR") or REPO_ROOT / "results") / str(norad)


def utc_now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0, tzinfo=None)


def json_time(time: datetime) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ")


def write_text(path: Path, text: str) -> None:
    """Writes to a temporary name in the same folder, then renames."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as file:
            file.write(text)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def write_json(path: Path, value: Any) -> None:
    write_text(path, json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def read_json_or_none(path: Path) -> Any:
    """The content of a JSON file, or None when it is missing or unreadable."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


class StatusWriter:
    """Keeps results/<norad>/status.json up to date while the pipeline runs."""

    def __init__(self, norad: int) -> None:
        self.norad = norad
        self.folder = results_folder(norad)
        self.path = self.folder / "status.json"
        self.started_at = self._start_time()

    def _start_time(self) -> datetime:
        # The API writes `running` before it starts the chain. That moment is
        # when the user pressed the button, so it is kept.
        before = read_json_or_none(self.path)
        if isinstance(before, dict) and before.get("state") == "running" and before.get("started_at_utc"):
            try:
                return datetime.strptime(before["started_at_utc"], "%Y-%m-%dT%H:%M:%SZ")
            except (TypeError, ValueError):
                pass
        return utc_now()

    def _fields_found(self) -> int:
        fields = read_json_or_none(self.folder / "fields.json")
        if isinstance(fields, dict) and isinstance(fields.get("fields"), list):
            return len(fields["fields"])
        return 0

    def _write(self, state: str, step: int | None, message: str, finished: bool) -> None:
        running = state == "running"
        write_json(
            self.path,
            {
                "norad": self.norad,
                "state": state,
                "stage": "pipeline" if running else None,
                "step": step if running else None,
                "step_name": STEP_NAMES[step] if running and step is not None else None,
                "message": message,
                "started_at_utc": json_time(self.started_at),
                "finished_at_utc": json_time(utc_now()) if finished else None,
                "fields_found": self._fields_found(),
            },
        )

    def running(self, step: int, message: str) -> None:
        self._write("running", step, message, finished=False)

    def finish(self, state: str, message: str) -> None:
        """Ends the run with `ready`, `not_decodable`, `decoded` or `failed`."""
        self._write(state, None, message, finished=True)


class Log:
    """results/<norad>/log.md: what the pipeline did and decided, in order."""

    def __init__(self, norad: int, mode: str) -> None:
        self.path = results_folder(norad) / "log.md"
        self.lines = [
            f"# Decoding log for satellite {norad}",
            "",
            f"Run started {json_time(utc_now())}. Mode: {mode}.",
            DATA_CREDIT,
        ]
        self._save()

    def _save(self) -> None:
        write_text(self.path, "\n".join(self.lines) + "\n")

    def step(self, step: int) -> None:
        self.lines += ["", f"## Step {step}: {STEP_NAMES[step]}", ""]
        self._save()

    def note(self, text: str) -> None:
        self.lines.append(f"- {utc_now():%H:%M:%S} {text}")
        self._save()


class FieldsFile:
    """results/<norad>/fields.json. Saved after every change, so it is valid at every moment of a run."""

    def __init__(self, norad: int, satellite: str, layout_notes: list[str]) -> None:
        self.path = results_folder(norad) / "fields.json"
        self.norad = norad
        self.satellite = satellite
        self.layout_notes = layout_notes
        self.fields: list[dict[str, Any]] = []
        self.save()

    def add(self, field: dict[str, Any]) -> None:
        self.fields.append(field)
        self.save()

    def save(self) -> None:
        write_json(
            self.path,
            {
                "satellite": self.satellite,
                "norad": self.norad,
                "method": "blind (no documentation consulted)",
                "generated": json_time(utc_now()),
                "layout_notes": self.layout_notes,
                "fields": self.fields,
            },
        )


def write_table(path: Path, columns: list[str], rows: list[dict[str, str]]) -> None:
    """Writes a CSV file with a header row. A missing cell stays empty."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=columns, restval="", lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise
