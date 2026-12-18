"""GET /api/satellites and GET /api/satellites/<norad>/status
(contracts/README.md, section 5)."""

import json
import shutil
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.api import satellites
from backend.api.main import create_app
from backend.api.settings import Settings
from backend.api.status import make_status, status_path, write_status
from backend.api.tests.conftest import EXAMPLES, write
from backend.check.checks import schema_problems

EXAMPLE_ANSWER = json.loads((EXAMPLES / "api" / "satellites.json").read_text(encoding="utf-8"))
STARTED = "2026-12-18T13:02:11Z"
FINISHED = "2026-12-18T13:05:00Z"

# One status for every state that can be on disk.
STATUSES = {
    "running_download": make_status(99999, "running", stage="download", message="Downloading", started_at_utc=STARTED),
    "running_pipeline": make_status(99999, "running", stage="pipeline", started_at_utc=STARTED),
    "ready": make_status(99999, "ready", started_at_utc=STARTED, finished_at_utc=FINISHED),
    "not_decodable": make_status(
        99999, "not_decodable", message="The data looks encrypted.", started_at_utc=STARTED, finished_at_utc=FINISHED
    ),
    "decoded": make_status(99999, "decoded", started_at_utc=STARTED, finished_at_utc=FINISHED, fields_found=5),
    "failed": make_status(
        99999, "failed", message="The download failed: no answer", started_at_utc=STARTED, finished_at_utc=FINISHED
    ),
}


def get_list(client: TestClient) -> dict[int, dict[str, Any]]:
    answer = client.get("/api/satellites")
    assert answer.status_code == 200
    assert schema_problems(answer.json(), "api_satellites.schema.json") == []
    return {entry["norad"]: entry for entry in answer.json()["satellites"]}


def get_status(client: TestClient, norad: int = 99999) -> dict[str, Any]:
    answer = client.get(f"/api/satellites/{norad}/status")
    assert answer.status_code == 200
    assert schema_problems(answer.json(), "status.schema.json") == []
    return answer.json()


def assert_error(answer: Any, status_code: int, part_of_message: str) -> None:
    assert answer.status_code == status_code
    assert list(answer.json()) == ["error"]
    assert part_of_message in answer.json()["error"]


# --- the list ----------------------------------------------------------------


def test_decoded_satellite_gives_the_example_answer(settings: Settings, client: TestClient) -> None:
    write_status(settings.results_dir, STATUSES["decoded"])
    answer = client.get("/api/satellites").json()
    assert answer["satellites"] == EXAMPLE_ANSWER["satellites"]
    assert schema_problems(answer, "api_satellites.schema.json") == []


def test_list_follows_the_order_of_satellites_json(settings: Settings, client: TestClient) -> None:
    write(settings.satellites_file, "[99998, 99999]")
    assert list(get_list(client)) == [99998, 99999]


def test_result_is_shown_only_for_a_decoded_satellite(client: TestClient) -> None:
    # The example status is a running pipeline with five fields on disk.
    entry = get_list(client)[99999]
    assert entry["state"] == "running"
    assert entry["result"] is None


def test_nothing_on_disk_means_not_checked(settings: Settings, client: TestClient) -> None:
    shutil.rmtree(settings.data_dir)
    shutil.rmtree(settings.results_dir)
    assert get_list(client)[99999] == {
        "norad": 99999,
        "name": "Satellite 99999",
        "state": "not_checked",
        "message_count": None,
        "first_message_utc": None,
        "last_message_utc": None,
        "tle": None,
        "result": None,
    }


def test_without_the_shortlist_file_the_name_comes_from_meta_json(settings: Settings, client: TestClient) -> None:
    (settings.data_dir / "shortlist.json").unlink()
    entry = get_list(client)[99999]
    assert entry["name"] == "Example-Sat"
    assert entry["tle"] is None
    assert entry["message_count"] == 7


def test_shortlist_file_that_lists_other_satellites_is_still_used(settings: Settings, client: TestClient) -> None:
    # Max adds a satellite to satellites.json before the shortlist command ran again.
    write(settings.satellites_file, "[99999, 99998, 99997]")
    entries = get_list(client)
    assert entries[99999]["name"] == "Example-Sat"
    assert entries[99997]["name"] == "Satellite 99997"


def test_missing_satellites_json_is_an_error(settings: Settings, client: TestClient) -> None:
    settings.satellites_file.unlink()
    assert_error(client.get("/api/satellites"), 500, "satellites.json is missing")


def test_broken_shortlist_file_is_an_error(settings: Settings, client: TestClient) -> None:
    write(settings.data_dir / "shortlist.json", '{"satellites": []}')
    assert_error(client.get("/api/satellites"), 500, "data/shortlist.json breaks the contract")


# --- the status --------------------------------------------------------------


@pytest.mark.parametrize("name", list(STATUSES))
def test_status_on_disk_is_the_answer(settings: Settings, client: TestClient, name: str) -> None:
    write_status(settings.results_dir, STATUSES[name])
    assert get_status(client) == STATUSES[name]
    assert get_list(client)[99999]["state"] == STATUSES[name]["state"]


def test_example_status_is_the_answer(client: TestClient) -> None:
    example = json.loads((EXAMPLES / "results" / "99999" / "status.json").read_text(encoding="utf-8"))
    assert get_status(client) == example


def test_no_status_file_means_not_checked(client: TestClient) -> None:
    assert get_status(client, 99998) == make_status(99998, "not_checked")


@pytest.mark.parametrize("norad", ["12345", "abc", "99999x", "-1", "0"])
def test_satellite_that_is_not_on_the_shortlist_is_404(client: TestClient, norad: str) -> None:
    assert_error(client.get(f"/api/satellites/{norad}/status"), 404, f"Satellite {norad} is not on the shortlist.")


def test_unexpected_failure_keeps_the_error_shape(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_arguments: object) -> None:
        raise RuntimeError("the disk is gone")

    monkeypatch.setattr(satellites, "read_status", fail)
    client = TestClient(create_app(settings), raise_server_exceptions=False)
    assert_error(client.get("/api/satellites/99999/status"), 500, "the disk is gone")
    assert_error(client.get("/api/satellites"), 500, "the disk is gone")


# --- broken files of one satellite -------------------------------------------


def assert_failed_with(client: TestClient, part_of_message: str) -> None:
    status = get_status(client)
    assert status["state"] == "failed"
    assert part_of_message in status["message"]
    entries = get_list(client)
    assert entries[99999]["state"] == "failed"
    assert entries[99999]["result"] is None
    # The other satellite is not affected.
    assert entries[99998]["state"] == "not_checked"


def test_broken_status_file_is_reported_as_failed(settings: Settings, client: TestClient) -> None:
    write(status_path(settings.results_dir, 99999), '{"state": "decoded"}')
    assert_failed_with(client, "results/99999/status.json breaks the contract")


def test_status_file_of_another_satellite_is_reported_as_failed(settings: Settings, client: TestClient) -> None:
    write(status_path(settings.results_dir, 99999), json.dumps(make_status(99998, "ready")))
    assert_failed_with(client, "norad is 99998, the folder is 99999")


def test_decoded_without_fields_file_is_reported_as_failed(settings: Settings, client: TestClient) -> None:
    write_status(settings.results_dir, STATUSES["decoded"])
    (settings.results_dir / "99999" / "fields.json").unlink()
    assert_failed_with(client, "results/99999/fields.json is missing")


def test_decoded_with_broken_fields_file_is_reported_as_failed(settings: Settings, client: TestClient) -> None:
    write_status(settings.results_dir, STATUSES["decoded"])
    write(settings.results_dir / "99999" / "fields.json", "{}")
    assert_failed_with(client, "results/99999/fields.json breaks the contract")


def test_broken_meta_file_is_reported_as_failed(settings: Settings, client: TestClient) -> None:
    write_status(settings.results_dir, STATUSES["ready"])
    write(settings.data_dir / "99999" / "meta.json", "not json")
    assert_failed_with(client, "data/99999/meta.json breaks the contract")


def test_broken_meta_file_does_not_hide_a_running_chain(settings: Settings, client: TestClient) -> None:
    # "Try again" starts the download, which writes meta.json anew.
    write_status(settings.results_dir, STATUSES["running_download"])
    write(settings.data_dir / "99999" / "meta.json", "not json")
    assert get_status(client)["state"] == "running"
    assert get_list(client)[99999]["message_count"] is None


def test_status_that_breaks_the_contract_is_not_written(settings: Settings) -> None:
    with pytest.raises(ValueError, match="breaks the contract"):
        write_status(settings.results_dir, make_status(99999, "running"))
