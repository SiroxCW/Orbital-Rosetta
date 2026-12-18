"""Step 5 and 6: the decoder file and its test on all messages.

The tests that compile need the Kaitai Struct compiler. Where it is not
installed they are skipped, and the pipeline itself then reports the decoder
as not tested.
"""

import shutil
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from backend.pipeline import decoder_check, run
from backend.pipeline.decoded import decoded_values, write_decoded
from backend.pipeline.decoder_check import COMPILER, FAILED, NOT_TESTED, PASSED, DecoderTest, check_decoder
from backend.pipeline.framing import Parsed, crc16_x25, parse_all
from backend.pipeline.inputs import Message
from backend.pipeline.ksy import TypeLayout, decoder_id, ksy_text, type_layouts
from backend.pipeline.message_types import type_labels
from backend.pipeline.outputs import Log, StatusWriter, write_text
from backend.pipeline.physics import DecodedColumn
from backend.pipeline.sorting import Sorted
from backend.pipeline.tests.helpers import EXAMPLE_NORAD

RADIO_HEADER = bytes.fromhex("8A9082A0988A608A9082A682606103F0")
START = datetime(2026, 1, 1)
ORBIT = {
    "frame_utc": "2026-01-01 00:00:00",
    "time_quality": "ok",
    "rx_illum": "sunlit",
    "rx_lat": "1.0",
    "rx_lon": "2.0",
    "rx_alt_km": "500.0",
}
MARKERS = {"len6": [0]}
COLUMNS = [
    DecodedColumn("battery_voltage_v", "len6_01", 1, "u16 BE", 0.001),
    DecodedColumn("uptime_s", "len6_01", 3, "u24 LE", 1.0),
    DecodedColumn("panel_temperature", "len6_02", 5, "i8", 1.0),
]
FIELDS = [
    {
        "name": column.column.replace("_", " "),
        "unit": "",
        "formula": "raw",
        "confidence": "medium",
        "evidence": 'Made for a test: with "quotes" and a colon.',
        "columns": [column.column],
    }
    for column in COLUMNS
]
needs_compiler = pytest.mark.skipif(
    shutil.which(COMPILER) is None, reason="the Kaitai Struct compiler is not installed"
)


def messages() -> list[Message]:
    """Two types of 6 bytes, told apart by their first byte, and three messages that hold no field.

    Type 01: battery voltage (u16 BE at 1), uptime (three bytes LE at 3).
    Type 02: panel temperature (i8 at 5). Every fourth message ends with its checksum.
    """
    raws = []
    for number in range(40):
        if number % 2:
            payload = bytes([2, number, 0, 0, 0, (number - 20) % 256])
        else:
            payload = b"\x01" + (7000 + number).to_bytes(2, "big") + (70000 * number).to_bytes(3, "little")
        raw = RADIO_HEADER + payload
        raws.append(raw + crc16_x25(raw).to_bytes(2, "little") if number % 4 == 0 else raw)
    raws += [b"TEXT ONLY", RADIO_HEADER + bytes([1, 2, 3, 4, 5, 6, 7, 8, 9]), RADIO_HEADER + bytes([3, 0, 0, 0, 0, 0])]
    return [
        Message(row, raw, "TEST-JN88ee", START + timedelta(seconds=40 * row), ORBIT) for row, raw in enumerate(raws)
    ]


@pytest.fixture
def results(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("ROSETTA_RESULTS_DIR", str(tmp_path / "results"))
    folder = tmp_path / "results" / str(EXAMPLE_NORAD)
    folder.mkdir(parents=True)
    return folder


def write_files(folder: Path, in_decoder: list[DecodedColumn]) -> tuple[list[Parsed], list[TypeLayout]]:
    """Writes decoded.csv from COLUMNS and decoder.ksy from `in_decoder`."""
    parsed = parse_all(messages())
    labels = type_labels(parsed, MARKERS)
    write_decoded(folder / "decoded.csv", parsed, labels, decoded_values(parsed, labels, COLUMNS))
    layouts = type_layouts(parsed, labels, MARKERS, in_decoder)
    write_text(folder / "decoder.ksy", ksy_text(EXAMPLE_NORAD, "Test-Sat", layouts, FIELDS))
    return parsed, layouts


def check(folder: Path, parsed: list[Parsed], layouts: list[TypeLayout]) -> DecoderTest:
    return check_decoder(folder / "decoder.ksy", decoder_id(EXAMPLE_NORAD), folder / "decoded.csv", parsed, layouts)


def test_layout_holds_length_markers_and_whether_a_checksum_was_seen(results: Path) -> None:
    _, layouts = write_files(results, COLUMNS)
    assert [(layout.label, layout.length, layout.markers, layout.checksum_seen) for layout in layouts] == [
        ("len6_01", 6, [(0, 1)], True),
        ("len6_02", 6, [(0, 2)], False),
    ]
    assert [column.column for column in layouts[0].columns] == ["battery_voltage_v", "uptime_s"]


def test_decoder_file_names_each_field_at_its_offset_with_its_type(results: Path) -> None:
    write_files(results, COLUMNS)
    text = (results / "decoder.ksy").read_text(encoding="utf-8")
    assert f"  id: rosetta_{EXAMPLE_NORAD}\n" in text
    assert '        value: "_root.is_telemetry and (_io.size == 6 or _io.size == 8) and marker_0 == 1"\n' in text
    assert '        value: "_root.is_telemetry and (_io.size == 6) and marker_0 == 2"\n' in text
    assert "      battery_voltage_v_raw:\n        pos: 1\n        type: u2be\n" in text
    assert '      battery_voltage_v:\n        value: "battery_voltage_v_raw * 0.001"\n' in text
    assert "      panel_temperature:\n        pos: 5\n        type: s1\n" in text
    assert '(uptime_s_byte_0 << 0) | (uptime_s_byte_1 << 8) | (uptime_s_byte_2 << 16)' in text
    assert "Only the satellite's team can confirm them" in text
    assert "CC BY-SA 4.0" in text


def test_without_the_compiler_the_decoder_is_reported_as_not_tested(
    results: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parsed, layouts = write_files(results, COLUMNS)
    monkeypatch.setattr(decoder_check.shutil, "which", lambda name: None)
    result = check(results, parsed, layouts)
    assert result.state == NOT_TESTED
    assert "was not tested" in result.summary
    assert (results / "decoder.ksy").exists()


@needs_compiler
def test_decoder_that_gives_the_values_of_decoded_csv_in_every_message_passes(results: Path) -> None:
    parsed, layouts = write_files(results, COLUMNS)
    result = check(results, parsed, layouts)
    assert result.state == PASSED, result.summary
    # 20 messages of type 01 with two fields, 20 of type 02 with one. Three messages hold no field.
    assert "was run on all 43 messages" in result.summary
    assert "the same 60 values as decoded.csv, in 40 messages, and no value in the other 3 messages" in result.summary
    # The folder the compiler wrote into is gone.
    assert sorted(path.name for path in results.iterdir()) == ["decoded.csv", "decoder.ksy"]


@needs_compiler
def test_decoder_that_reads_a_field_at_the_wrong_offset_fails(results: Path) -> None:
    shifted = [DecodedColumn("battery_voltage_v", "len6_01", 2, "u16 BE", 0.001), *COLUMNS[1:]]
    parsed, layouts = write_files(results, shifted)
    result = check(results, parsed, layouts)
    assert result.state == FAILED
    assert "20 values differ from decoded.csv" in result.summary


@needs_compiler
def test_decoder_that_decodes_messages_of_another_type_fails(results: Path) -> None:
    parsed, layouts = write_files(results, COLUMNS)
    without_marker = [TypeLayout(layout.label, layout.length, [], layout.checksum_seen, layout.columns) for layout in layouts]
    write_text(results / "decoder.ksy", ksy_text(EXAMPLE_NORAD, "Test-Sat", without_marker, FIELDS))
    assert check(results, parsed, without_marker).state == FAILED


@needs_compiler
def test_decoder_file_that_does_not_compile_fails(results: Path) -> None:
    parsed, layouts = write_files(results, COLUMNS)
    write_text(results / "decoder.ksy", "meta:\n  id: rosetta_99999\nseq:\n  - id: broken\n    type: no_such_type\n")
    result = check(results, parsed, layouts)
    assert result.state == FAILED
    assert "did not compile" in result.summary


def test_decoder_that_fails_its_test_is_removed_and_the_report_says_so(
    results: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parsed, layouts = write_files(results, COLUMNS)
    monkeypatch.setattr(run, "check_decoder", lambda *arguments: DecoderTest(FAILED, "3 values differ."))
    sorted_messages = Sorted(parsed, type_labels(parsed, MARKERS), [], [], MARKERS)
    notes: list[str] = []
    result = run.run_decoder_test(
        EXAMPLE_NORAD,
        sorted_messages,
        COLUMNS,
        layouts,
        lambda decoder_note: notes.append(decoder_note),
        StatusWriter(EXAMPLE_NORAD),
        Log(EXAMPLE_NORAD, "test"),
    )
    assert result.state == FAILED
    assert not (results / "decoder.ksy").exists()
    assert notes == ["3 values differ."]
    assert "3 values differ." in (results / "log.md").read_text(encoding="utf-8")


def test_without_fields_no_decoder_is_written_or_tested(results: Path) -> None:
    parsed = parse_all(messages())
    sorted_messages = Sorted(parsed, type_labels(parsed, MARKERS), [], [], MARKERS)
    notes: list[str] = []
    result = run.run_decoder_test(
        EXAMPLE_NORAD,
        sorted_messages,
        [],
        [],
        lambda decoder_note: notes.append(decoder_note),
        StatusWriter(EXAMPLE_NORAD),
        Log(EXAMPLE_NORAD, "test"),
    )
    assert result.state == NOT_TESTED
    assert notes == [run.NO_DECODER]
    assert not (results / "decoder.ksy").exists()
