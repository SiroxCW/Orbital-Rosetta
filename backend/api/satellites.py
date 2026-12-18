"""Reads what is on disk for the shortlist satellites and builds the answers
of GET /api/satellites and GET /api/satellites/<norad>/status."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend.api.settings import Settings
from backend.api.status import Status, make_status, now_utc, status_path
from backend.check.checks import norad_problems, read_checked_json, status_rule_problems


class ApiError(Exception):
    """Ends a request with an answer in the shape of contracts/examples/api/error.json."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


@dataclass(frozen=True)
class Satellite:
    """Everything the list needs about one satellite."""

    status: Status
    meta: dict[str, Any] | None
    fields: dict[str, Any] | None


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


def read_status(settings: Settings, norad: int) -> tuple[Status | None, str | None]:
    """What status.json says, or the reason why it cannot be used."""
    path = status_path(settings.results_dir, norad)
    if not path.is_file():
        return make_status(norad, "not_checked"), None
    status, problems = read_checked_json(path, "status.schema.json")
    problems = problems or status_rule_problems(status, norad)
    if problems:
        return None, f"The file results/{norad}/status.json breaks the contract: {problems[0]}"
    return status, None


def read_satellite(settings: Settings, norad: int) -> Satellite:
    """A broken file of one satellite must not take the whole list down. The
    satellite is reported as failed instead, with the file in the message."""
    status, problem = read_status(settings, norad)
    if status is None:
        return Satellite(make_status(norad, "failed", message=problem or ""), None, None)
    data, results = settings.data_dir / str(norad), settings.results_dir / str(norad)
    meta, meta_problem = read_own_json(data / "meta.json", "meta.schema.json", f"data/{norad}/meta.json", norad)
    if status["state"] == "running":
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


def current_status(settings: Settings, norad: int) -> Status:
    return read_satellite(settings, norad).status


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
        result = {"source": "pipeline", "generated": fields["generated"], "field_count": len(fields["fields"])}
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


def satellites_answer(settings: Settings) -> dict[str, Any]:
    entries = shortlist_entries(settings)
    satellites = [
        list_entry(norad, read_satellite(settings, norad), entries.get(norad))
        for norad in shortlist_numbers(settings)
    ]
    return {"generated_utc": now_utc(), "satellites": satellites}
