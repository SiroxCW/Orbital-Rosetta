"""Step 3: radio header, checksum, duplicates, message types, value candidates."""

import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from backend.pipeline.candidates import build_type
from backend.pipeline.framing import Parsed, crc16_x25, duplicate_rows, parse_all, split
from backend.pipeline.inputs import Message
from backend.pipeline.message_types import checked_markers, length_groups, type_labels
from backend.pipeline.outputs import Log, StatusWriter
from backend.pipeline.run import run
from backend.pipeline.sorting import sort_messages
from backend.pipeline.tests.helpers import EXAMPLE_NORAD, EXAMPLES, FixedModel, checked_files, run_contract_check

ACCESS_OK = {"access": "ok"}
SAYS_READY = {"verdict": "ready", "cause": "none", "reason": "Structured."}
RADIO_HEADER = bytes.fromhex("8A9082A0988A608A9082A682606103F0")
START = datetime(2026, 1, 1)


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    shutil.copytree(EXAMPLES / "data", tmp_path / "data")
    monkeypatch.setenv("ROSETTA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ROSETTA_RESULTS_DIR", str(tmp_path / "results"))
    return tmp_path


def message(row: int, payload: bytes, seconds: int | None = None) -> Message:
    time = START + timedelta(seconds=10 * row if seconds is None else seconds)
    return Message(row, RADIO_HEADER + payload, "TEST-JN88ee", time, {"time_quality": "ok", "rx_illum": "sunlit"})


def with_checksum(raw: bytes) -> bytes:
    return raw + crc16_x25(raw).to_bytes(2, "little")


# --- parts of a message ------------------------------------------------------


def test_checksum_function_gives_the_published_check_value() -> None:
    assert crc16_x25(b"123456789") == 0x906E


def test_checksum_is_removed_only_when_it_verifies() -> None:
    raw = RADIO_HEADER + bytes(range(20))
    assert split(with_checksum(raw)) == (RADIO_HEADER, bytes(range(20)), True)
    assert split(raw + b"\xa1\xb2") == (RADIO_HEADER, bytes(range(20)) + b"\xa1\xb2", False)


def test_frame_length_counts_the_header_and_not_the_checksum() -> None:
    (parsed,) = parse_all([Message(0, with_checksum(RADIO_HEADER + bytes(16)), "S", START, {})])
    assert parsed.frame_length == 32


def test_duplicate_is_the_same_payload_within_30_seconds_from_any_station() -> None:
    receptions = [(0, b"a"), (30, b"a"), (61, b"a"), (61, b"b"), (10, b"a"), (500, b"b")]
    times = [(START + timedelta(seconds=seconds), payload) for seconds, payload in receptions]
    # Row 4 was received at second 10, so it is the duplicate of row 0, and row 1 of row 4.
    assert duplicate_rows(times) == [False, True, False, False, True, False]


def test_same_message_with_and_without_checksum_is_a_duplicate() -> None:
    raw = RADIO_HEADER + bytes(range(16))
    first = Message(0, raw, "ONE", START, {})
    second = Message(1, with_checksum(raw), "TWO", START + timedelta(seconds=1), {})
    assert [parsed.duplicate for parsed in parse_all([first, second])] == [False, True]


# --- message types -----------------------------------------------------------


def two_layouts(count: int) -> list[Message]:
    """Messages of one length whose first byte is 1 or 2, plus a few short ones and one text."""
    messages = [message(row, bytes([1 + row % 2, row % 256]) + bytes(6)) for row in range(count)]
    messages.append(message(count, b"BEACON TEXT"))
    messages.append(Message(count + 1, b"TEXT ONLY", "TEST", START, {"time_quality": "ok", "rx_illum": "sunlit"}))
    return messages


def test_low_count_bytes_near_the_start_are_offered_as_type_markers() -> None:
    (group,) = length_groups(parse_all(two_layouts(400)))
    assert group.length == 8
    assert list(group.marker_candidates) == [0]
    # Counted over distinct payloads: the second byte repeats after 256 messages.
    assert group.marker_candidates[0] == {1: 128, 2: 128}


def test_model_can_only_choose_markers_that_code_offered() -> None:
    groups = length_groups(parse_all(two_layouts(400)))
    assert checked_markers({"groups": [{"length": 8, "marker_offsets": [0], "reason": "Two layouts."}]}, groups) == {
        8: ([0], "Two layouts.")
    }
    assert checked_markers({"groups": [{"length": 8, "marker_offsets": [3], "reason": "x"}]}, groups) is None
    assert checked_markers({"groups": [{"length": 9, "marker_offsets": [], "reason": "x"}]}, groups) is None
    assert checked_markers({"answer": "none"}, groups) is None


def test_labels_carry_the_marker_values_and_text_is_kept_apart() -> None:
    parsed = parse_all(two_layouts(4))
    assert type_labels(parsed, {"len8": [0]}) == ["len8_01", "len8_02", "len8_01", "len8_02", "text", "text_no_header"]
    assert type_labels(parsed, {})[:2] == ["len8", "len8"]


# --- messages without a radio header ------------------------------------------


def without_header(row: int, body: bytes) -> Message:
    return Message(row, body, "TEST-JN88ee", START + timedelta(seconds=10 * row), {"time_quality": "ok", "rx_illum": "sunlit"})


def headerless_messages(count: int, first_row: int = 0) -> list[Message]:
    """Binary messages of 8 bytes without a radio header. The first byte is 1 or 2."""
    return [
        without_header(first_row + number, bytes([0xF1 + number % 2, number % 256, 0xFF, 0x80]) + bytes(4))
        for number in range(count)
    ]


def test_message_without_a_radio_header_is_its_own_payload_and_is_grouped_by_length() -> None:
    parsed = parse_all(headerless_messages(400))
    assert all(item.header == b"" and len(item.payload) == 8 for item in parsed)
    assert set(type_labels(parsed, {})) == {"noheader_len8"}
    (group,) = length_groups(parsed)
    assert (group.label, group.length, group.has_header, len(group.members)) == ("noheader_len8", 8, False, 400)
    assert list(group.marker_candidates) == [0]


def test_group_without_a_radio_header_reaches_the_value_candidates(folder: Path) -> None:
    model = FixedModel([{"groups": [{"length": 8, "marker_offsets": [], "reason": "One layout."}]}])
    log = Log(EXAMPLE_NORAD, "test")
    result = sort_messages(headerless_messages(800), model, "instructions", StatusWriter(EXAMPLE_NORAD), log)
    (message_type,) = result.types
    assert (message_type.label, message_type.length, len(message_type.members)) == ("noheader_len8", 8, 800)
    assert message_type.candidates
    text = log.path.read_text(encoding="utf-8")
    assert "No AX.25 radio header was found" in text
    assert "800 messages are binary and have no radio header" in text
    assert "Message length 8 B without a radio header: no type marker" in text
    assert "No message type has" not in text
    assert "no radio header" in model.questions[0] and "after the\nradio header" not in model.questions[0]
    assert any("is the whole message, which has no radio header" in note for note in result.layout_notes)


def test_same_length_with_and_without_a_radio_header_stays_two_groups(folder: Path) -> None:
    # The same number of bytes after a header and in a whole message is a coincidence, not one type.
    messages = two_layouts(800) + headerless_messages(800, first_row=900)
    answers = [
        {"groups": [{"length": 8, "marker_offsets": [0], "reason": "Two layouts."}]},
        {"groups": [{"length": 8, "marker_offsets": [], "reason": "One layout."}]},
    ]
    model = FixedModel(answers)
    result = sort_messages(messages, model, "instructions", StatusWriter(EXAMPLE_NORAD), Log(EXAMPLE_NORAD, "test"))
    assert sorted(message_type.label for message_type in result.types) == ["len8_01", "len8_02", "noheader_len8"]
    assert result.markers == {"len8": [0]}
    assert [len(message_type.members) for message_type in result.types] == [800, 400, 400]
    assert "after the\nradio header" in model.questions[0]


def test_messages_with_a_radio_header_are_asked_about_and_sorted_as_before(folder: Path) -> None:
    model = FixedModel([{"groups": [{"length": 8, "marker_offsets": [0], "reason": "Two layouts."}]}])
    sort_messages(two_layouts(800), model, "instructions", StatusWriter(EXAMPLE_NORAD), Log(EXAMPLE_NORAD, "test"))
    (question,) = model.questions
    assert question.startswith(
        "A satellite sends several kinds of message. They were grouped by payload length (the bytes after the\n"
        "radio header). In each group, the listed offsets near the start of the payload take only a few\nvalues."
    )


def test_sorting_uses_the_models_markers_and_logs_its_reason(folder: Path) -> None:
    model = FixedModel([{"groups": [{"length": 8, "marker_offsets": [0], "reason": "Two layouts."}]}])
    log = Log(EXAMPLE_NORAD, "test")
    result = sort_messages(two_layouts(800), model, "instructions", StatusWriter(EXAMPLE_NORAD), log)
    assert sorted(message_type.label for message_type in result.types) == ["len8_01", "len8_02"]
    assert "Reason given by model fixed-test-model: Two layouts." in log.path.read_text(encoding="utf-8")
    assert any("offset [0] select the message type" in note for note in result.layout_notes)


def test_unusable_marker_answers_fall_back_to_length_only_and_say_so(folder: Path) -> None:
    model = FixedModel([{"groups": "?"}, {"groups": "?"}])
    log = Log(EXAMPLE_NORAD, "test")
    result = sort_messages(two_layouts(800), model, "instructions", StatusWriter(EXAMPLE_NORAD), log)
    assert [message_type.label for message_type in result.types] == ["len8"]
    assert "no usable answer about type markers" in log.path.read_text(encoding="utf-8")


# --- value candidates --------------------------------------------------------


def parsed_with(payloads: list[bytes]) -> list[Parsed]:
    return parse_all([message(row, payload) for row, payload in enumerate(payloads)])


def test_right_byte_order_is_kept_and_the_wrong_one_dropped() -> None:
    slow_ramp = [(1000 + 3 * row).to_bytes(2, "little") for row in range(400)]
    kinds = {(candidate.offset, candidate.kind) for candidate in build_type("len2", parsed_with(slow_ramp)).candidates}
    assert (0, "u16 LE") in kinds
    assert (0, "u16 BE") not in kinds


def test_values_around_zero_are_read_as_signed() -> None:
    around_zero = [((row % 21) - 10).to_bytes(2, "little", signed=True) for row in range(400)]
    candidates = build_type("len2", parsed_with(around_zero)).candidates
    (little,) = [candidate for candidate in candidates if candidate.offset == 0 and candidate.kind.endswith("LE")]
    assert little.kind == "i16 LE"
    assert (little.low, little.high) == (-10, 10)


def test_bytes_that_never_change_are_no_candidates() -> None:
    constant_then_counter = [b"\x07\x07" + bytes([row % 256]) for row in range(400)]
    offsets = {candidate.offset for candidate in build_type("len3", parsed_with(constant_then_counter)).candidates}
    assert 0 not in offsets
    assert 2 in offsets


# --- the whole run -----------------------------------------------------------


def test_full_run_on_the_example_writes_files_that_keep_the_contract(folder: Path) -> None:
    code = run(EXAMPLE_NORAD, check_only=False, make_model=lambda: FixedModel([ACCESS_OK, SAYS_READY]), min_messages=5)
    results = folder / "results" / str(EXAMPLE_NORAD)
    status = json.loads((results / "status.json").read_text(encoding="utf-8"))
    assert code == 0
    assert status["state"] == "decoded"
    done = run_contract_check(EXAMPLE_NORAD, folder)
    assert done.returncode == 0, done.stdout + done.stderr
    files = checked_files(done)
    assert (files["status.json"], files["fields.json"], files["decoded.csv"]) == ("ok", "ok", "ok")
    assert json.loads((results / "fields.json").read_text(encoding="utf-8"))["satellite"] == "Example-Sat"
    assert "# Decoding report: Example-Sat (99999)" in (results / "report.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("meta", [None, "{}", '{"name": "  "}', '{"name": 7}', "not json"])
def test_without_a_name_in_meta_the_satellite_is_called_by_its_number(folder: Path, meta: str | None) -> None:
    path = folder / "data" / str(EXAMPLE_NORAD) / "meta.json"
    path.unlink() if meta is None else path.write_text(meta, encoding="utf-8")
    code = run(EXAMPLE_NORAD, check_only=False, make_model=lambda: FixedModel([ACCESS_OK, SAYS_READY]), min_messages=5)
    results = folder / "results" / str(EXAMPLE_NORAD)
    assert code == 0
    assert json.loads((results / "fields.json").read_text(encoding="utf-8"))["satellite"] == "NORAD 99999"
    assert "The satellite is called NORAD 99999 in the results." in (results / "log.md").read_text(encoding="utf-8")


def test_satellite_name_is_never_given_to_the_model(folder: Path) -> None:
    model = FixedModel([ACCESS_OK, SAYS_READY])
    assert run(EXAMPLE_NORAD, check_only=False, make_model=lambda: model, min_messages=5) == 0
    assert all("Example-Sat" not in question for question in model.questions)


def test_decoded_rows_copy_the_orbit_context_and_link_by_row(folder: Path) -> None:
    run(EXAMPLE_NORAD, check_only=False, make_model=lambda: FixedModel([ACCESS_OK, SAYS_READY]), min_messages=5)
    lines = (folder / "results" / str(EXAMPLE_NORAD) / "decoded.csv").read_text(encoding="utf-8").splitlines()
    header = lines[0].split(",")
    row_3 = dict(zip(header, lines[4].split(",")))
    assert row_3["frame_row"] == "3"
    assert row_3["frame_utc"] == "2026-12-11 17:55:03"
    assert row_3["time_quality"] == "fixed_-2h"
    assert row_3["frame_type"] == "text"
    assert (row_3["rx_illum"], row_3["rx_lat"], row_3["rx_lon"], row_3["rx_alt_km"]) == ("eclipse", "38.9", "-4.2", "521.0")


def test_second_full_run_removes_the_decoded_file_of_the_first_until_step_5(folder: Path) -> None:
    results = folder / "results" / str(EXAMPLE_NORAD)
    results.mkdir(parents=True)
    (results / "decoded.csv").write_text("old", encoding="utf-8")
    run(EXAMPLE_NORAD, check_only=False, make_model=lambda: FixedModel([ACCESS_OK, SAYS_READY]), min_messages=5)
    assert (results / "decoded.csv").read_text(encoding="utf-8").startswith("frame_row,")
