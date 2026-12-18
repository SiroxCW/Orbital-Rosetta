"""A result made by hand is shown while the app has no decoded result of
its own (contracts/README.md, section 4, `reference/<norad>/`)."""

import json
import shutil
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
    assert answer["has"] == {
        "frames": True,
        "orbit": True,
        "decoded": True,
        "log": True,
        "report": True,
        "decoder": True,
        "run_log": False,
    }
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
def test_a_run_without_a_result_keeps_the_reference_below_its_status(
    own: dict[str, Any], settings: Settings, client: TestClient
) -> None:
    put_reference(settings)
    write_status(settings.results_dir, own)
    # What a started run leaves behind must not replace the result made by hand.
    write(settings.results_dir / str(NORAD) / "log.md", "# Log\n\n- Step 1 started.\n")
    if own["state"] == "running":
        # A run that is on disk but not alive would be reported as stopped.
        client.app.state.runs.is_active = lambda norad: True  # type: ignore[attr-defined]
        client.app.state.runs.died = lambda norad: False  # type: ignore[attr-defined]
    listed = entry(client)
    assert listed["state"] == own["state"]
    assert listed["result"]["source"] == "reference"
    assert status(client) == own
    answer = detail(client)
    assert answer["status"] == own
    assert answer["fields"]["generated"] == EXAMPLE_FIELDS["generated"]
    assert answer["has"]["decoded"] is True
    assert client.get(f"/api/satellites/{NORAD}/decoded").status_code == 200
    # The log below the result is the one of the manual test. The run has its own.
    assert "Made by hand" in client.get(f"/api/satellites/{NORAD}/log").json()["text"]
    assert answer["has"]["run_log"] is True
    assert "Step 1 started" in client.get(f"/api/satellites/{NORAD}/run-log").json()["text"]


def test_a_run_that_stopped_keeps_the_reference(settings: Settings, client: TestClient) -> None:
    put_reference(settings)
    write_status(settings.results_dir, make_status(NORAD, "running", stage="download", started_at_utc=STARTED))
    client.app.state.runs.died = lambda norad: True  # type: ignore[attr-defined]
    listed = entry(client)
    assert listed["state"] == "failed"
    assert listed["result"]["source"] == "reference"


def test_a_run_without_a_result_and_without_a_reference_shows_only_its_status(
    settings: Settings, client: TestClient
) -> None:
    put_reference(settings)
    shutil.rmtree(settings.reference_dir)
    own = make_status(NORAD, "failed", message="The download failed.", started_at_utc=STARTED, finished_at_utc=FINISHED)
    write_status(settings.results_dir, own)
    assert entry(client)["result"] is None
    answer = detail(client)
    assert (answer["fields"], answer["fields_problem"]) == (None, None)
    assert answer["has"]["run_log"] is False
    assert client.get(f"/api/satellites/{NORAD}/run-log").status_code == 404


def test_no_run_log_is_offered_for_a_reference_without_a_run(settings: Settings, client: TestClient) -> None:
    put_reference(settings)
    assert detail(client)["has"]["run_log"] is False


def test_the_apps_own_result_comes_before_the_reference(settings: Settings, client: TestClient) -> None:
    folder = put_reference(settings)
    fields = dict(EXAMPLE_FIELDS, method="made by hand")
    write(folder / "fields.json", json.dumps(fields))
    own = settings.results_dir / str(NORAD)
    write(own / "fields.json", json.dumps(EXAMPLE_FIELDS))
    write_status(settings.results_dir, make_status(NORAD, "decoded", started_at_utc=STARTED, finished_at_utc=FINISHED, fields_found=5))
    assert entry(client)["result"]["source"] == "pipeline"
    assert detail(client)["fields"]["method"] == EXAMPLE_FIELDS["method"]


def put_both(settings: Settings) -> None:
    """A decoded result of the app and, next to it, one made by hand."""
    folder = put_reference(settings)
    write(folder / "fields.json", json.dumps(dict(EXAMPLE_FIELDS, method="made by hand")))
    own = settings.results_dir / str(NORAD)
    write(own / "fields.json", json.dumps(EXAMPLE_FIELDS))
    write(own / "log.md", "# Log\n\n- Written by the pipeline.\n")
    decoded = make_status(NORAD, "decoded", started_at_utc=STARTED, finished_at_utc=FINISHED, fields_found=5)
    write_status(settings.results_dir, decoded)


def picked(client: TestClient, call: str, source: str) -> Any:
    answer = client.get(f"/api/satellites/{NORAD}/{call}", params={"source": source})
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_both_results_stay_reachable_after_a_decoded_run(settings: Settings, client: TestClient) -> None:
    put_both(settings)
    # Without a pick the app's own result is shown, and the list names only that one.
    assert entry(client)["result"]["source"] == "pipeline"
    own = detail(client)
    assert (own["shown"], own["sources"]) == ("pipeline", {"pipeline": True, "reference": True})
    assert own["reference_generated"] == EXAMPLE_FIELDS["generated"]
    assert own["fields"]["method"] == EXAMPLE_FIELDS["method"]
    by_hand = picked(client, "detail", "reference")
    assert (by_hand["shown"], by_hand["fields"]["method"]) == ("reference", "made by hand")
    assert by_hand["has"]["decoded"] is True
    assert by_hand["has"]["run_log"] is False
    assert "Made by hand" in picked(client, "log", "reference")["text"]
    assert "Written by the pipeline" in picked(client, "log", "pipeline")["text"]
    assert picked(client, "decoded", "reference")["row_count"] > 0
    assert client.get(f"/api/satellites/{NORAD}/decoder", params={"source": "reference"}).status_code == 200
    assert client.get(f"/api/satellites/{NORAD}/decoder", params={"source": "pipeline"}).status_code == 404


def test_fields_of_a_run_can_be_picked_while_the_reference_is_the_default(
    settings: Settings, client: TestClient
) -> None:
    put_reference(settings)
    own = settings.results_dir / str(NORAD)
    write(own / "fields.json", json.dumps(dict(EXAMPLE_FIELDS, fields=EXAMPLE_FIELDS["fields"][:2])))
    failed = make_status(NORAD, "failed", message="Step 4 broke.", started_at_utc=STARTED, finished_at_utc=FINISHED)
    write_status(settings.results_dir, failed)
    assert detail(client)["shown"] == "reference"
    so_far = picked(client, "detail", "pipeline")
    assert (so_far["shown"], len(so_far["fields"]["fields"])) == ("pipeline", 2)
    assert so_far["status"] == failed


def test_a_pick_that_is_not_there_falls_back_to_what_the_app_shows(settings: Settings, client: TestClient) -> None:
    put_reference(settings)
    assert picked(client, "detail", "pipeline")["shown"] == "reference"
    assert picked(client, "detail", "something else")["shown"] == "reference"
    shutil.rmtree(settings.reference_dir)
    answer = picked(client, "detail", "reference")
    assert (answer["shown"], answer["sources"], answer["reference_generated"]) == (
        "pipeline",
        {"pipeline": False, "reference": False},
        None,
    )


def test_broken_reference_is_reported_and_not_skipped(settings: Settings, client: TestClient) -> None:
    folder = put_reference(settings)
    write(folder / "fields.json", json.dumps(dict(EXAMPLE_FIELDS, norad=12345)))
    answer = status(client)
    assert answer["state"] == "failed"
    assert "reference/99999/fields.json breaks the contract" in answer["message"]
    assert entry(client)["result"] is None


def test_broken_reference_under_a_run_keeps_the_runs_status(settings: Settings, client: TestClient) -> None:
    folder = put_reference(settings)
    write(folder / "fields.json", json.dumps(dict(EXAMPLE_FIELDS, norad=12345)))
    own = make_status(NORAD, "not_decodable", message="Too few messages.", started_at_utc=STARTED, finished_at_utc=FINISHED)
    write_status(settings.results_dir, own)
    assert status(client) == own
    assert entry(client)["result"] is None
    assert "reference/99999/fields.json breaks the contract" in detail(client)["fields_problem"]


def test_reference_folder_is_found_in_the_repository_root(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ROSETTA_REFERENCE_DIR", raising=False)
    assert Settings.load().reference_dir == REPO_ROOT / "reference"


def test_reference_folder_can_be_moved(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    monkeypatch.setenv("ROSETTA_REFERENCE_DIR", str(tmp_path))
    assert Settings.load().reference_dir == tmp_path
