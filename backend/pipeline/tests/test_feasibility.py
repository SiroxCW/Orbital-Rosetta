"""Step 2: the feasibility check."""

import json
import random
import shutil
from datetime import datetime
from pathlib import Path

import pytest

from backend.pipeline.feasibility import NOT_DECODABLE, READY, checked_answer, fixed_limit_verdict, measure
from backend.pipeline.framing import radio_header_length
from backend.pipeline.inputs import Message, read_messages
from backend.pipeline.run import run
from backend.pipeline.tests.helpers import EXAMPLE_NORAD, EXAMPLES, FixedModel, checked_files, run_contract_check

ACCESS_OK = {"access": "ok"}
SAYS_READY = {"verdict": "ready", "cause": "none", "reason": "Compression ratio 0.4 and many steady positions."}
SAYS_RANDOM = {"verdict": "not_decodable", "cause": "random", "reason": "Compression ratio 1.0."}
RADIO_HEADER = bytes.fromhex("8A9082A0988A608A9082A682606103F0")


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    shutil.copytree(EXAMPLES / "data", tmp_path / "data")
    monkeypatch.setenv("ROSETTA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ROSETTA_RESULTS_DIR", str(tmp_path / "results"))
    return tmp_path


def read_status(folder: Path) -> dict:
    return json.loads((folder / "results" / str(EXAMPLE_NORAD) / "status.json").read_text(encoding="utf-8"))


def message(row: int, body: bytes, illumination: str = "sunlit") -> Message:
    orbit = {"time_quality": "ok", "rx_illum": illumination}
    return Message(row=row, raw=RADIO_HEADER + body, observer="TEST-JN88ee", frame_utc=datetime(2026, 1, 1), orbit=orbit)


def test_radio_header_is_found_in_the_example_and_not_in_text(folder: Path) -> None:
    assert {radio_header_length(message.raw) for message in read_messages(EXAMPLE_NORAD)} == {16}
    assert radio_header_length(b"Error_CRC") == 0
    assert radio_header_length(bytes.fromhex("D8A99019C45D257F9B")) == 0


def test_check_on_the_example_ends_in_not_decodable_with_a_valid_status(folder: Path) -> None:
    model = FixedModel([ACCESS_OK])
    code = run(EXAMPLE_NORAD, check_only=True, make_model=lambda: model)
    status = read_status(folder)
    assert code == 0
    assert status["state"] == NOT_DECODABLE
    assert "Only 7 messages" in status["message"]
    assert status["finished_at_utc"] is not None
    # Too few messages is a fixed limit. The model is not asked to judge it.
    assert len(model.questions) == 1
    done = run_contract_check(EXAMPLE_NORAD, folder)
    assert done.returncode == 0, done.stdout + done.stderr
    assert checked_files(done)["status.json"] == "ok"


def test_access_test_passes_when_the_model_declines_to_answer_it(folder: Path) -> None:
    # Seen with grok-4.7 on 18 December 2026: it answered the access test with a refusal, because
    # the question holds no measurements. The model was reachable, so the run must go on.
    model = FixedModel([{"error": "refused", "reason": "no telemetry measurements to judge"}])
    assert run(EXAMPLE_NORAD, check_only=True, make_model=lambda: model) == 0
    assert read_status(folder)["state"] == NOT_DECODABLE


def test_model_verdict_ready_ends_the_check_in_ready(folder: Path) -> None:
    model = FixedModel([ACCESS_OK, SAYS_READY])
    code = run(EXAMPLE_NORAD, check_only=True, make_model=lambda: model, min_messages=5)
    assert code == 0
    assert read_status(folder)["state"] == READY
    # The model sees measured numbers, never raw messages.
    assert '"compression_ratio"' in model.questions[1]
    assert checked_files(run_contract_check(EXAMPLE_NORAD, folder))["status.json"] == "ok"


def test_model_verdict_random_ends_in_not_decodable_and_is_logged(folder: Path) -> None:
    code = run(EXAMPLE_NORAD, check_only=False, make_model=lambda: FixedModel([ACCESS_OK, SAYS_RANDOM]), min_messages=5)
    status = read_status(folder)
    log = (folder / "results" / str(EXAMPLE_NORAD) / "log.md").read_text(encoding="utf-8")
    assert code == 0
    assert status["state"] == NOT_DECODABLE
    assert "random noise" in status["message"]
    assert "Reason given by the model: Compression ratio 1.0." in log


def test_model_is_asked_a_second_time_when_the_form_is_wrong(folder: Path) -> None:
    model = FixedModel([ACCESS_OK, {"verdict": "maybe"}, SAYS_READY])
    assert run(EXAMPLE_NORAD, check_only=True, make_model=lambda: model, min_messages=5) == 0
    assert read_status(folder)["state"] == READY


def test_two_unusable_answers_end_in_failed(folder: Path) -> None:
    model = FixedModel([ACCESS_OK, {"verdict": "maybe"}, {"verdict": "ready", "cause": "random", "reason": "x"}])
    assert run(EXAMPLE_NORAD, check_only=True, make_model=lambda: model, min_messages=5) == 1
    assert read_status(folder)["state"] == "failed"


def test_answer_form() -> None:
    assert checked_answer(SAYS_READY) == ("ready", "none", SAYS_READY["reason"])
    assert checked_answer({"verdict": "ready", "cause": "none", "reason": " "}) is None
    assert checked_answer({"verdict": "not_decodable", "cause": "none", "reason": "x"}) is None


def test_random_bodies_measure_as_random_and_structured_ones_do_not() -> None:
    generator = random.Random(7)
    noise = [message(row, generator.randbytes(40)) for row in range(400)]
    counter = [message(row, b"\x01\x00" + row.to_bytes(2, "little") + bytes(36)) for row in range(400)]
    measured_noise, measured_counter = measure(noise), measure(counter)
    assert measured_noise.compression_ratio > 0.95
    assert measured_noise.length_groups[0].steady_position_share == 0
    assert measured_counter.compression_ratio < 0.5
    assert measured_counter.length_groups[0].steady_position_share > 0.9


def test_sunlit_and_eclipse_count_only_trusted_times() -> None:
    untrusted = Message(2, RADIO_HEADER + b"\x00" * 8, "TEST", datetime(2026, 1, 1), {"time_quality": "bad", "rx_illum": "eclipse"})
    measured = measure([message(0, b"\x01" * 8), message(1, b"\x02" * 8, "eclipse"), untrusted])
    assert (measured.sunlit, measured.eclipse) == (1, 1)


def test_fixed_limits_for_too_few_messages_and_plain_text() -> None:
    texts = [message(row, f"BEACON NUMBER {row}".encode()) for row in range(50)]
    measured = measure(texts)
    assert fixed_limit_verdict(measured, min_messages=1000).cause == "too_few"
    assert fixed_limit_verdict(measured, min_messages=10).cause == "plain_text"
    assert fixed_limit_verdict(measure([message(row, bytes([row, 0, 0, 255])) for row in range(50)]), 10) is None
