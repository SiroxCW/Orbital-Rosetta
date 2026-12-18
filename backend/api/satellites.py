"""Reads what is on disk for the shortlist satellites and builds the answers
of GET /api/satellites and GET /api/satellites/<norad>/status."""

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

from backend.api.errors import ApiError
from backend.api.runs import Runs
from backend.api.settings import Settings
from backend.api.status import Status, make_status, now_utc, read_status
from backend.check.checks import norad_problems, read_checked_json


# Who made a result: the pipeline of this app, or a person by hand before
# the build (contracts/README.md, section 4, "reference").
Source = Literal["pipeline", "reference"]


@dataclass(frozen=True)
class Satellite:
    """Everything the list needs about one satellite."""

    status: Status
    meta: dict[str, Any] | None
    fields: dict[str, Any] | None
    source: Source = "pipeline"
    # Why the result made by hand cannot be shown under the app's own status.
    reference_problem: str | None = None

    def result_dir(self, settings: Settings) -> Path:
        """The folder this satellite's result files are read from."""
        folder = settings.reference_dir if self.source == "reference" else settings.results_dir
        return folder / str(self.status["norad"])


def shortlist_numbers(settings: Settings) -> list[int]:
    path = settings.satellites_file
    if not path.is_file():
        raise ApiError(500, "satellites.json is missing, so there is no shortlist.")
    numbers, problems = read_checked_json(path, "satellites.schema.json")
    if problems:
        raise ApiError(500, f"satellites.json breaks the contract: {problems[0]}")
    return numbers


def on_shortlist(settings: Settings, norad_text: str) -> int:
    """The satellite number of an address, or the 404 of the contract."""
    numbers = shortlist_numbers(settings)
    if norad_text.isascii() and norad_text.isdigit() and int(norad_text) in numbers:
        return int(norad_text)
    raise ApiError(404, f"Satellite {norad_text} is not on the shortlist.")


def shortlist_entries(settings: Settings) -> dict[int, dict[str, Any]]:
    """Name and newest orbit record by satellite number. Empty until the shortlist command ran."""
    path = settings.data_dir / "shortlist.json"
    if not path.is_file():
        return {}
    shortlist, problems = read_checked_json(path, "shortlist.schema.json")
    if problems:
        raise ApiError(500, f"data/shortlist.json breaks the contract: {problems[0]}")
    return {entry["norad"]: entry for entry in shortlist["satellites"]}


def read_own_json(path: Path, schema_name: str, shown: str, norad: int) -> tuple[dict[str, Any] | None, str | None]:
    """The content of a JSON file of one satellite, or the reason why it cannot be used."""
    if not path.is_file():
        return None, None
    value, problems = read_checked_json(path, schema_name)
    problems = problems or norad_problems(value, norad)
    if problems:
        return None, f"The file {shown} breaks the contract: {problems[0]}"
    return value, None


def reference_message(fields: dict[str, Any]) -> str:
    return f"Manual test from {fields['generated'][:10]}. Not a run of this app."


def with_reference(settings: Settings, own: Satellite) -> Satellite:
    """A satellite without a decoded result of the app, together with the
    result that was made by hand for it, when there is one. A broken one is
    reported, not skipped: otherwise nobody would find out why it is not shown."""
    norad = own.status["norad"]
    shown = f"reference/{norad}/fields.json"
    path = settings.reference_dir / str(norad) / "fields.json"
    fields, problem = read_own_json(path, "fields.schema.json", shown, norad)
    if own.status["state"] != "not_checked":
        # A run that is going on, that failed or that found nothing to decode
        # keeps its own status. The result made by hand stays below it.
        if fields is None:
            return replace(own, reference_problem=problem)
        return replace(own, fields=fields, source="reference")
    # The app has nothing to say yet: the result made by hand stands in.
    if problem:
        return Satellite(make_status(norad, "failed", message=problem), own.meta, None)
    if fields is None:
        return own
    status = make_status(
        norad,
        "decoded",
        message=reference_message(fields),
        finished_at_utc=fields["generated"],
        fields_found=len(fields["fields"]),
    )
    return Satellite(status, own.meta, fields, source="reference")


def read_satellite(settings: Settings, runs: Runs, norad: int) -> Satellite:
    """What the app shows for a satellite: its own decoded result, and as
    long as there is none, its own status with the result made by hand."""
    own = own_satellite(settings, runs, norad)
    if own.status["state"] == "decoded":
        return own
    return with_reference(settings, own)


def own_satellite(settings: Settings, runs: Runs, norad: int) -> Satellite:
    """What the app's own files say. A broken file of one satellite must not
    take the whole list down. The satellite is reported as failed instead,
    with the file in the message."""
    status, problem = read_status(settings.results_dir, norad)
    if status is None:
        return Satellite(make_status(norad, "failed", message=problem or ""), None, None)
    data, results = settings.data_dir / str(norad), settings.results_dir / str(norad)
    meta, meta_problem = read_own_json(data / "meta.json", "meta.schema.json", f"data/{norad}/meta.json", norad)
    if status["state"] == "running":
        if runs.died(norad):
            # Without this the start page would wait forever and offer no button.
            message = "The run stopped before it finished. Start it again."
            stopped = make_status(norad, "failed", message=message, started_at_utc=status["started_at_utc"])
            return Satellite(stopped, meta, None)
        # A running chain is rewriting the files. Its progress comes first.
        return Satellite(status, meta, None)
    if meta_problem:
        return Satellite(make_status(norad, "failed", message=meta_problem), None, None)
    fields = None
    if status["state"] == "decoded":
        shown = f"results/{norad}/fields.json"
        fields, problem = read_own_json(results / "fields.json", "fields.schema.json", shown, norad)
        if fields is None:
            problem = problem or f"The state is decoded, but {shown} is missing."
            return Satellite(make_status(norad, "failed", message=problem), meta, None)
    return Satellite(status, meta, fields)


def current_status(settings: Settings, runs: Runs, norad: int) -> Status:
    return read_satellite(settings, runs, norad).status


def list_entry(norad: int, satellite: Satellite, shortlist_entry: dict[str, Any] | None) -> dict[str, Any]:
    meta, fields = satellite.meta, satellite.fields
    if shortlist_entry is not None:
        name = shortlist_entry["name"]
    elif meta is not None:
        name = meta["name"]
    else:
        # The schema asks for a text. This one claims nothing beyond the number.
        name = f"Satellite {norad}"
    result = None
    if fields is not None:
        result = {"source": satellite.source, "generated": fields["generated"], "field_count": len(fields["fields"])}
    return {
        "norad": norad,
        "name": name,
        "state": satellite.status["state"],
        "message_count": meta["message_count"] if meta else None,
        "first_message_utc": meta["first_message_utc"] if meta else None,
        "last_message_utc": meta["last_message_utc"] if meta else None,
        "tle": shortlist_entry["tle"] if shortlist_entry else None,
        "result": result,
    }


def satellites_answer(settings: Settings, runs: Runs) -> dict[str, Any]:
    entries = shortlist_entries(settings)
    satellites = [
        list_entry(norad, read_satellite(settings, runs, norad), entries.get(norad))
        for norad in shortlist_numbers(settings)
    ]
    return {"generated_utc": now_utc(), "satellites": satellites}
