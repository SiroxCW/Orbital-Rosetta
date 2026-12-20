"""The calls that only the detail view uses."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.api.detail import as_text, example_rows, typed_column
from backend.api.settings import Settings
from backend.api.status import make_status, write_status
from backend.api.tests.conftest import EXAMPLES, write

NORAD = 99999
DECODED_STATUS = make_status(NORAD, "decoded", fields_found=5)


def get(client: TestClient, call: str, norad: int = NORAD) -> Any:
    answer = client.get(f"/api/satellites/{norad}/{call}")
    assert answer.status_code == 200, answer.text
    return answer.json()


def assert_error(client: TestClient, call: str, status_code: int, part_of_message: str, norad: int = NORAD) -> None:
    answer = client.get(f"/api/satellites/{norad}/{call}")
    assert answer.status_code == status_code
    assert list(answer.json()) == ["error"]
    assert part_of_message in answer.json()["error"]


# --- the overview ------------------------------------------------------------


def test_overview_of_a_decoded_satellite(settings: Settings, client: TestClient) -> None:
    write_status(settings.results_dir, DECODED_STATUS)
    detail = get(client, "detail")
    assert detail["satellite"]["name"] == "Example-Sat"
    assert detail["satellite"]["result"]["field_count"] == 5
    assert detail["status"] == DECODED_STATUS
    assert detail["fields"] == json.loads((EXAMPLES / "results" / "99999" / "fields.json").read_text(encoding="utf-8"))
    assert detail["fields_problem"] is None
    assert detail["has"] == {
        "frames": True,
        "orbit": True,
        "decoded": True,
        "log": False,
        "report": False,
        "decoder": False,
        "run_log": False,
    }


def test_overview_shows_the_fields_found_so_far_while_the_pipeline_runs(client: TestClient) -> None:
    # The example status is a running pipeline with five fields on disk.
    detail = get(client, "detail")
    assert detail["status"]["state"] == "running"
    assert len(detail["fields"]["fields"]) == 5


def test_overview_of_a_satellite_with_nothing_on_disk(client: TestClient) -> None:
    detail = get(client, "detail", norad=99998)
    assert detail["status"]["state"] == "not_checked"
    assert detail["fields"] is None
    assert set(detail["has"].values()) == {False}


def test_overview_names_a_broken_fields_file(settings: Settings, client: TestClient) -> None:
    write(settings.results_dir / "99999" / "fields.json", "{}")
    detail = get(client, "detail")
    assert detail["fields"] is None
    assert "results/99999/fields.json breaks the contract" in detail["fields_problem"]


# --- tables ------------------------------------------------------------------


def test_decoded_table_has_one_list_per_column(client: TestClient) -> None:
    table = get(client, "decoded")
    assert table["row_count"] == 7
    columns = table["columns"]
    assert columns["frame_row"] == [0, 1, 2, 3, 4, 5, 6]
    assert columns["time_quality"][3] == "fixed_-2h"
    assert columns["batt_mv"] == [7412, 7420, 7420, None, 7198, 7190, 7305]
    assert columns["temp_c"][4] == -2.1
    # A column that is empty in every row stays a column.
    assert columns["record_utc"] == [None] * 7
    assert columns["record_type"][3] is None


def test_orbit_table(client: TestClient) -> None:
    columns = get(client, "orbit")["columns"]
    assert columns["mag_expected_nt"][0] == 38950
    assert columns["rx_illum"][3] == "eclipse"
    assert columns["frame_utc"][3] == "2026-12-11 17:55:03"


def test_orbit_table_has_the_sun_position_of_every_row(client: TestClient) -> None:
    answer = get(client, "orbit")
    sun = answer["sun"]
    assert len(sun["lat"]) == len(sun["lon"]) == answer["row_count"]
    # Row 0 was received on 10 December at 06:01 UTC: the sun is far south
    # and stands over the Indian Ocean, a quarter turn east of Greenwich.
    assert sun["lat"][0] == pytest.approx(-22.9, abs=0.1)
    assert sun["lon"][0] == pytest.approx(87.9, abs=0.5)


def test_table_follows_a_changed_file(settings: Settings, client: TestClient) -> None:
    assert get(client, "decoded")["row_count"] == 7
    path = settings.results_dir / "99999" / "decoded.csv"
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    write(path, "".join(lines[:-1]))
    assert get(client, "decoded")["row_count"] == 6


def test_table_with_a_row_of_the_wrong_length_is_an_error(settings: Settings, client: TestClient) -> None:
    write(settings.results_dir / "99999" / "decoded.csv", "frame_row,frame_utc\n0\n")
    assert_error(client, "decoded", 500, "decoded.csv, line 2: 1 cells, the header has 2.")


def test_numbers_and_texts_in_a_column() -> None:
    assert typed_column(["7", "7.0", "", "-2.5"]) == [7, 7, None, -2.5]
    assert typed_column(["ok", "", "bad"]) == ["ok", None, "bad"]
    # Not a value a JSON answer can carry, and forbidden by the contract.
    assert typed_column(["1", "NaN"]) == ["1", "NaN"]
    # Underscore labels like "1_0" must stay strings and 64-bit ints must not lose precision.
    assert typed_column(["1_0", "2_0"]) == ["1_0", "2_0"]
    assert typed_column(["9007199254740993"]) == [9007199254740993]


@pytest.mark.parametrize("call", ["decoded", "orbit", "frames/0", "examples", "log", "run-log", "report", "decoder"])
def test_file_that_is_not_there_is_404(client: TestClient, call: str) -> None:
    assert_error(client, call, 404, "for this satellite yet", norad=99998)


@pytest.mark.parametrize(
    "call", ["detail", "decoded", "orbit", "frames/0", "examples", "log", "run-log", "report", "decoder"]
)
def test_satellite_that_is_not_on_the_shortlist_is_404(client: TestClient, call: str) -> None:
    assert_error(client, call, 404, "Satellite 12345 is not on the shortlist.", norad=12345)


# --- single messages, texts, the decoder -------------------------------------


def test_one_message_as_it_was_received(client: TestClient) -> None:
    assert get(client, "frames/3") == {
        "row": 3,
        "received": "2026-12-11 19:55:03",
        "hex": "8A9082A0988A608A9082A682606103F04558414D504C452D53415420424541434F4E",
        "observation_id": None,
        "observer": "EXAMPLE3-IN80dk",
    }
    assert get(client, "frames/0")["observation_id"] == "9000001"


@pytest.mark.parametrize("row", ["7", "-1", "abc"])
def test_message_row_that_does_not_exist(client: TestClient, row: str) -> None:
    assert_error(client, f"frames/{row}", 404, f"frames.csv has no row {row}")


def test_bytes_as_text_keep_one_character_per_byte() -> None:
    assert as_text(b"\x00Hi ~\x7f\xff") == "·Hi ~··"
    assert as_text(b"") == ""


def test_example_rows_are_spread_over_the_file() -> None:
    assert example_rows(["a", "b", "c", "d", "e", "f", "g"], 3) == [0, 3, 6]
    assert example_rows(["a", "b"], 3) == [0, 1]
    assert example_rows([], 3) == []


def test_example_rows_hold_different_messages() -> None:
    # Rows 0 to 2 are copies of each other, and so are rows 3 and 4.
    assert example_rows(["a", "a", "a", "b", "b"], 3) == [0, 3]
    assert example_rows(["a", "b", "b", "b", "c", "b", "b"], 3) == [0, 3, 4]


def test_three_example_messages_as_text(client: TestClient) -> None:
    answer = get(client, "examples")
    assert answer["message_count"] == 7
    assert [message["row"] for message in answer["messages"]] == [0, 3, 6]
    assert answer["messages"][1] == {
        "row": 3,
        "received": "2026-12-11 19:55:03",
        "observer": "EXAMPLE3-IN80dk",
        "byte_count": 34,
        "text": "······`·····`a··EXAMPLE-SAT BEACON",
    }
    # Both /examples and /frames/{row} cache against frames.csv and must coexist cleanly.
    assert get(client, "frames/3")["row"] == 3
    assert get(client, "examples")["message_count"] == 7


def test_example_message_that_is_not_hex_is_an_error(settings: Settings, client: TestClient) -> None:
    write(settings.data_dir / str(NORAD) / "frames.csv", "2026-12-10 06:01:10|XYZ|9000001|EXAMPLE1-JN88ee\n")
    assert_error(client, "examples", 500, "frames.csv, row 0: the message is not hex")


def test_log_and_report_are_passed_on_as_text(settings: Settings, client: TestClient) -> None:
    write(settings.results_dir / "99999" / "log.md", "# Log\n\nTried the sum of two values.\n")
    write(settings.results_dir / "99999" / "report.md", "# Report\n")
    assert get(client, "log") == {"text": "# Log\n\nTried the sum of two values.\n"}
    assert get(client, "report") == {"text": "# Report\n"}


def test_decoder_is_offered_as_a_download(settings: Settings, client: TestClient) -> None:
    write(settings.results_dir / "99999" / "decoder.ksy", "meta:\n  id: example\n")
    answer = client.get("/api/satellites/99999/decoder")
    assert answer.status_code == 200
    assert answer.text == "meta:\n  id: example\n"
    assert 'filename="decoder-99999.ksy"' in answer.headers["content-disposition"]


def test_large_answers_are_compressed(client: TestClient) -> None:
    answer = client.get("/api/satellites/99999/decoded", headers={"Accept-Encoding": "gzip"})
    assert answer.headers["content-encoding"] == "gzip"
    assert answer.json()["row_count"] == 7
