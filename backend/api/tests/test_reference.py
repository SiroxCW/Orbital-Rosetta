"""A result made by hand is shown while the app has no finished run
(contracts/README.md, section 4, `reference/<norad>/`)."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.api.settings import REPO_ROOT, Settings
from backend.api.status import make_status, write_status
from backend.api.tests.conftest import EXAMPLES, put_reference, write
from backend.check.checks import schema_problems

NORAD = 99999
EXAMPLE_FIELDS = json.loads((EXAMPLES / "results" / "99999" / "fields.json").read_text(encoding="utf-8"))
STARTED = "2026-12-18T13:02:11Z"
FINISHED = "2026-12-18T13:05:00Z"


def entry(client: TestClient) -> dict[str, Any]:
    answer = client.get("/api/satellites")
    assert answer.status_code == 200
    assert schema_problems(answer.json(), "api_satellites.schema.json") == []
    return next(item for item in answer.json()["satellites"] if item["norad"] == NORAD)


def status(client: TestClient) -> dict[str, Any]:
    answer = client.get(f"/api/satellites/{NORAD}/status")
    assert answer.status_code == 200
    assert schema_problems(answer.json(), "status.schema.json") == []
    return answer.json()


def detail(client: TestClient) -> dict[str, Any]:
    answer = client.get(f"/api/satellites/{NORAD}/detail")
    assert answer.status_code == 200
    return answer.json()


def test_reference_is_listed_as_decoded_with_its_source(settings: Settings, client: TestClient) -> None:
    put_reference(settings)
    listed = entry(client)
    assert listed["state"] == "decoded"
    assert listed["result"] == {
        "source": "reference",
        "generated": EXAMPLE_FIELDS["generated"],
        "field_count": len(EXAMPLE_FIELDS["fields"]),
    }
    # What is known about the messages still comes from the app's own data.
    assert listed["message_count"] == 7


def test_status_of_a_reference_says_that_it_is_a_manual_test(settings: Settings, client: TestClient) -> None:
    put_reference(settings)
    answer = status(client)
    assert answer["state"] == "decoded"
    assert answer["message"] == f"Manual test from {EXAMPLE_FIELDS['generated'][:10]}. Not a run of this app."
    assert answer["started_at_utc"] is None
    assert answer["finished_at_utc"] == EXAMPLE_FIELDS["generated"]
    assert answer["fields_found"] == len(EXAMPLE_FIELDS["fields"])


def test_detail_calls_serve_the_reference_files(settings: Settings, client: TestClient) -> None:
    put_reference(settings)
    answer = detail(client)
    assert answer["satellite"]["result"]["source"] == "reference"
    assert answer["fields"] == EXAMPLE_FIELDS
    assert answer["fields_problem"] is None
    assert answer["has"] == {"frames": True, "orbit": True, "decoded": True, "log": True, "report": True, "decoder": True}
    base = f"/api/satellites/{NORAD}"
    assert client.get(f"{base}/decoded").json()["row_count"] == 7
    assert client.get(f"{base}/report").json() == {"text": "# Report\n\nMade by hand.\n"}
    assert client.get(f"{base}/log").json() == {"text": "# Log\n\n- Made by hand.\n"}
    assert client.get(f"{base}/decoder").text == "meta:\n  id: example\n"


def test_reference_with_only_the_fields_file(settings: Settings, client: TestClient) -> None:
    folder = put_reference(settings)
    for name in ("decoded.csv", "report.md", "log.md", "decoder.ksy"):
        (folder / name).unlink()
    answer = detail(client)
    assert answer["fields"] == EXAMPLE_FIELDS
    assert answer["has"]["decoded"] is False
    assert client.get(f"/api/satellites/{NORAD}/decoded").status_code == 404


def test_without_a_reference_the_satellite_stays_not_checked(settings: Settings, client: TestClient) -> None:
    put_reference(settings).rename(settings.reference_dir / "somewhere-else")
    assert (entry(client)["state"], entry(client)["result"]) == ("not_checked", None)
    assert detail(client)["fields"] is None


@pytest.mark.parametrize(
    "own",
    [
        make_status(NORAD, "running", stage="download", message="Downloading", started_at_utc=STARTED),
        make_status(NORAD, "ready", started_at_utc=STARTED, finished_at_utc=FINISHED),
        make_status(NORAD, "not_decodable", message="Too few messages.", started_at_utc=STARTED, finished_at_utc=FINISHED),
        make_status(NORAD, "failed", message="The download failed: no answer", started_at_utc=STARTED, finished_at_utc=FINISHED),
    ],
    ids=lambda own: own["state"],
)
def test_the_apps_own_news_come_before_the_reference(own: dict[str, Any], settings: Settings, client: TestClient) -> None:
    put_reference(settings)
    write_status(settings.results_dir, own)
    if own["state"] == "running":
        # A run that is on disk but not alive would be reported as stopped.
        client.app.state.runs.is_active = lambda norad: True  # type: ignore[attr-defined]
        client.app.state.runs.died = lambda norad: False  # type: ignore[attr-defined]
    listed = entry(client)
    assert (listed["state"], listed["result"]) == (own["state"], None)
    answer = detail(client)
    assert answer["fields"] is None
    assert answer["has"]["decoded"] is False
    assert client.get(f"/api/satellites/{NORAD}/decoded").status_code == 404


def test_the_apps_own_result_comes_before_the_reference(settings: Settings, client: TestClient) -> None:
    folder = put_reference(settings)
    fields = dict(EXAMPLE_FIELDS, method="made by hand")
    write(folder / "fields.json", json.dumps(fields))
    own = settings.results_dir / str(NORAD)
    write(own / "fields.json", json.dumps(EXAMPLE_FIELDS))
    write_status(settings.results_dir, make_status(NORAD, "decoded", started_at_utc=STARTED, finished_at_utc=FINISHED, fields_found=5))
    assert entry(client)["result"]["source"] == "pipeline"
    assert detail(client)["fields"]["method"] == EXAMPLE_FIELDS["method"]


def test_broken_reference_is_reported_and_not_skipped(settings: Settings, client: TestClient) -> None:
    folder = put_reference(settings)
    write(folder / "fields.json", json.dumps(dict(EXAMPLE_FIELDS, norad=12345)))
    answer = status(client)
    assert answer["state"] == "failed"
    assert "reference/99999/fields.json breaks the contract" in answer["message"]
    assert entry(client)["result"] is None


def test_reference_folder_is_found_in_the_repository_root(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ROSETTA_REFERENCE_DIR", raising=False)
    assert Settings.load().reference_dir == REPO_ROOT / "reference"


def test_reference_folder_can_be_moved(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    monkeypatch.setenv("ROSETTA_REFERENCE_DIR", str(tmp_path))
    assert Settings.load().reference_dir == tmp_path
