"""Step 4, first test: values that add up. And the way from a finding to a field."""

import json
import random
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from backend.pipeline.candidates import MessageType, build_type
from backend.pipeline.decoded import FIXED_COLUMNS, decoded_values, write_decoded
from backend.pipeline.findings import checked_judgments, column_name, formula_factor
from backend.pipeline.framing import parse_all
from backend.pipeline.inputs import Message
from backend.pipeline.outputs import FieldsFile, Log, StatusWriter
from backend.pipeline.physics import NOT_BUILT, match_against_physics
from backend.pipeline.report import write_report
from backend.pipeline.sums import sum_findings
from backend.pipeline.tests.helpers import EXAMPLE_NORAD, FixedModel, checked_files, run_contract_check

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


def battery_type(count: int = 400, broken: int = 0) -> MessageType:
    """Messages with a noise byte, two cell voltages and their sum as pack voltage (u16 LE).

    In the first `broken` messages the pack voltage does not fit the cells.
    """
    generator = random.Random(3)
    messages = []
    for row in range(count):
        cell_1 = 3600 + generator.randrange(-200, 200)
        cell_2 = 3650 + generator.randrange(-200, 200)
        pack = cell_1 + cell_2 + (500 if row < broken else 0)
        payload = bytes([generator.randrange(256)]) + b"".join(
            value.to_bytes(2, "little") for value in (pack, cell_1, cell_2, generator.randrange(65536))
        )
        time = START + timedelta(seconds=40 * row)
        messages.append(Message(row, RADIO_HEADER + payload, "TEST-JN88ee", time, ORBIT))
    return build_type("len9", parse_all(messages))


@pytest.fixture
def results(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("ROSETTA_RESULTS_DIR", str(tmp_path / "results"))
    monkeypatch.setenv("ROSETTA_DATA_DIR", str(tmp_path / "data"))
    return tmp_path / "results" / str(EXAMPLE_NORAD)


def names(*triples: tuple[str, str | None, str, str]) -> dict:
    readings = [
        {"role": role, "name": name, "unit": unit, "formula": formula, "confidence": "high", "note": ""}
        for role, name, unit, formula in triples
    ]
    return {"findings": [{"id": 0, "reason": "Two cells in series.", "readings": readings}]}


NAMED = names(
    ("part 1", "battery cell 1 voltage", "mV", "raw"),
    ("part 2", "battery cell 2 voltage", "mV", "raw"),
    ("total", "battery pack voltage", "V", "raw / 1000"),
)


# --- the test itself ---------------------------------------------------------


def test_cells_that_add_up_to_the_pack_are_found_at_the_right_offsets() -> None:
    (finding,) = sum_findings(battery_type())
    assert [(reading.role, reading.candidate.offset, reading.candidate.kind) for reading in finding.readings] == [
        ("part 1", 3, "u16 LE"),
        ("part 2", 5, "u16 LE"),
        ("total", 1, "u16 LE"),
    ]
    assert finding.measured == {"share_of_messages_where_the_parts_add_up": 1.0, "number_of_parts": 2}
    assert "adds up to the value at offset 1 in 100.0% of 400 messages" in finding.readings[0].evidence


def cells_type(cells: int, total_first: bool, byte_order: str = "little") -> MessageType:
    """Messages with `cells` neighbouring cell voltages and their sum, with other bytes between them.

    The sum is rounded on board on its own, so it differs from the added cells by up to 2 counts.
    """
    generator = random.Random(9)
    messages = []
    for row in range(400):
        values = [3900 + generator.randrange(-300, 300) for _ in range(cells)]
        pack = (sum(values) + generator.randrange(-2, 3)).to_bytes(2, byte_order)
        parts = b"".join(value.to_bytes(2, byte_order) for value in values)
        filler = bytes([7, generator.randrange(256), generator.randrange(256)])
        payload = pack + filler + parts if total_first else parts + filler + pack
        messages.append(Message(row, RADIO_HEADER + payload, "TEST", START + timedelta(seconds=40 * row), ORBIT))
    return build_type("cells", parse_all(messages))


@pytest.mark.parametrize(
    ("cells", "total_first", "byte_order"),
    [(4, True, "little"), (4, False, "little"), (3, True, "big"), (8, False, "little")],
)
def test_several_cells_add_up_to_a_pack_that_is_not_next_to_them(cells: int, total_first: bool, byte_order: str) -> None:
    # Seen on real data on 18 December 2026: four values added up to a fifth one eleven bytes
    # away, and the test found nothing, because it tried only two parts.
    (finding,) = sum_findings(cells_type(cells, total_first, byte_order))
    first_cell = 5 if total_first else 0
    kind = "u16 BE" if byte_order == "big" else "u16 LE"
    assert [(reading.role, reading.candidate.offset, reading.candidate.kind) for reading in finding.readings] == [
        *[(f"part {number + 1}", first_cell + 2 * number, kind) for number in range(cells)],
        ("total", 0 if total_first else 2 * cells + 3, kind),
    ]
    assert finding.measured["number_of_parts"] == cells
    assert finding.measured["share_of_messages_where_the_parts_add_up"] == 1.0


def test_evidence_of_a_sum_names_all_parts() -> None:
    (finding,) = sum_findings(cells_type(4, total_first=True))
    assert finding.readings[0].evidence.startswith(
        "Together with the values at offset 7, 9 and 11 it adds up to the value at offset 0 in 100.0% of 400 messages"
    )
    assert finding.readings[4].evidence.startswith("Equals the sum of the values at offset 5, 7, 9 and 11 in 100.0%")
    assert "(a difference of up to 3 counts is allowed)" in finding.readings[4].evidence


def test_a_sum_that_holds_in_too_few_messages_is_no_finding() -> None:
    assert sum_findings(battery_type(broken=40)) == []
    assert len(sum_findings(battery_type(broken=4))) == 1


def test_a_copy_plus_a_value_near_zero_is_no_sum() -> None:
    generator = random.Random(5)
    messages = []
    for row in range(400):
        value = 3000 + generator.randrange(1000)
        parts = (value, generator.randrange(2), value)
        payload = b"".join(part.to_bytes(2, "little") for part in parts)
        messages.append(Message(row, RADIO_HEADER + payload, "TEST", START + timedelta(seconds=40 * row), ORBIT))
    assert sum_findings(build_type("len6", parse_all(messages))) == []


# --- from a finding to a field -----------------------------------------------


def test_formulas_other_than_raw_times_or_divided_by_a_number_are_refused() -> None:
    assert formula_factor("raw") == 1.0
    assert formula_factor("raw / 1000") == 0.001
    assert formula_factor("raw * 2.5") == 2.5
    for formula in ("raw + 3", "raw / 0", "2 * raw", "__import__('os')", ""):
        assert formula_factor(formula) is None


def test_model_answer_must_fit_the_findings() -> None:
    findings = sum_findings(battery_type())
    assert checked_judgments(NAMED, findings)[1] == []
    assert len(checked_judgments(NAMED, findings)[0]) == 3
    assert checked_judgments(names(("offset 9", "made up", "V", "raw")), findings) == (
        {},
        ["finding 0: the role is not one of the finding"],
    )
    assert checked_judgments(names(("total", "pack", "V", "raw ** 2")), findings)[0] == {}
    assert checked_judgments({"findings": [{"id": 5, "reason": "x", "readings": []}]}, findings) == (
        {},
        ["finding id 5 does not exist"],
    )


def test_one_reading_in_a_wrong_form_does_not_spoil_the_others() -> None:
    # Seen with grok-4.7 on 18 December 2026: one answer with a fault left all four findings of
    # the sunlight test without a name.
    findings = sum_findings(battery_type())
    too_long = names(("part 1", "battery cell 1 voltage", "mV", "raw"), ("total", "pack voltage " * 6, "V", "raw"))
    judgments, problems = checked_judgments(too_long, findings)
    assert [role for _, role in judgments] == ["part 1"]
    assert problems == ["finding 0: name is longer than 60 characters"]


def test_second_answer_fills_what_the_first_left_unusable(results: Path) -> None:
    faulty = names(("part 1", "battery cell 1 voltage", "mV", "raw"), ("total", "pack", "V", "raw ** 2"))
    model = FixedModel([faulty, names(("total", "battery pack voltage", "V", "raw / 1000"))])
    fields, _ = run_physics(results, model)
    assert [field["name"] for field in fields.fields] == [
        "battery cell 1 voltage",
        "part 2 at offset 5 (meaning unknown)",
        "battery pack voltage",
    ]
    assert "Your last answer could not be used: finding 0: formula must be" in model.questions[1]


def test_column_names_are_plain_and_never_used_twice() -> None:
    taken: set[str] = set()
    assert column_name("Battery pack voltage", "mV", taken) == "battery_pack_voltage_mv"
    assert column_name("Battery pack voltage", "mV", taken) == "battery_pack_voltage_mv_2"
    assert column_name("3.3 V rail", "", taken) == "value_3_3_v_rail"


def run_physics(results: Path, model: FixedModel) -> tuple[FieldsFile, list]:
    fields = FieldsFile(EXAMPLE_NORAD, "Test-Sat", ["made for a test"])
    log = Log(EXAMPLE_NORAD, "test")
    columns, _ = match_against_physics([battery_type()], model, "instructions", fields, StatusWriter(EXAMPLE_NORAD), log)
    return fields, columns


def test_named_findings_become_fields_with_evidence_that_keep_the_schema(results: Path) -> None:
    fields, _ = run_physics(results, FixedModel([NAMED]))
    written = json.loads((results / "fields.json").read_text(encoding="utf-8"))["fields"]
    assert [field["name"] for field in written] == [
        "battery cell 1 voltage",
        "battery cell 2 voltage",
        "battery pack voltage",
    ]
    assert written[2]["columns"] == ["battery_pack_voltage_v"]
    assert written[2]["formula"] == "raw / 1000"
    assert written[2]["evidence"].startswith("Equals the sum of the values at offset 3 and 5 in 100.0% of 400 messages")
    assert "Named by model fixed-test-model: Two cells in series." in written[2]["evidence"]
    assert {field["independent"] for field in written} == {"yes"}
    assert checked_files(run_contract_check(EXAMPLE_NORAD, results.parent.parent))["fields.json"] == "ok"


def test_question_about_the_names_does_not_hold_the_satellite_name(results: Path) -> None:
    model = FixedModel([NAMED])
    fields, _ = run_physics(results, model)
    assert fields.satellite == "Test-Sat"
    assert len(model.questions) == 1 and "Test-Sat" not in model.questions[0]


def test_what_the_model_cannot_name_stays_unknown(results: Path) -> None:
    unnamed = names(("part 1", None, "raw", "raw"), ("part 2", None, "raw", "raw"), ("total", None, "raw", "raw"))
    fields, _ = run_physics(results, FixedModel([unnamed]))
    assert [field["name"] for field in fields.fields] == [
        "part 1 at offset 3 (meaning unknown)",
        "part 2 at offset 5 (meaning unknown)",
        "total at offset 1 (meaning unknown)",
    ]
    assert {field["confidence"] for field in fields.fields} == {"none"}
    assert all("Named by model" not in field["evidence"] for field in fields.fields)
    assert all("gave it no name: Two cells in series." in field["evidence"] for field in fields.fields)


def test_two_unusable_answers_keep_the_findings_as_unknown(results: Path) -> None:
    fields, _ = run_physics(results, FixedModel([{"findings": "?"}, {"oops": 1}]))
    assert {field["confidence"] for field in fields.fields} == {"none"}
    assert "no usable names" in (results / "log.md").read_text(encoding="utf-8")
    assert checked_files(run_contract_check(EXAMPLE_NORAD, results.parent.parent))["fields.json"] == "ok"


def test_every_column_named_in_fields_exists_in_decoded_with_the_formula_applied(results: Path) -> None:
    fields, columns = run_physics(results, FixedModel([NAMED]))
    message_type = battery_type()
    labels = ["len9"] * len(message_type.members)
    values = decoded_values(message_type.members, labels, columns)
    write_decoded(results / "decoded.csv", message_type.members, labels, values)
    lines = (results / "decoded.csv").read_text(encoding="utf-8").splitlines()
    header = lines[0].split(",")
    assert header[: len(FIXED_COLUMNS)] == FIXED_COLUMNS
    assert all(column in header for field in fields.fields for column in field["columns"])
    first = dict(zip(header, lines[1].split(",")))
    cells = int(first["battery_cell_1_voltage_mv"]) + int(first["battery_cell_2_voltage_mv"])
    assert float(first["battery_pack_voltage_v"]) == pytest.approx(cells / 1000)


def test_report_names_every_field_and_what_stayed_unknown(results: Path) -> None:
    fields, _ = run_physics(results, FixedModel([NAMED]))
    message_type = battery_type()
    write_report(
        results / "report.md",
        "Test-Sat",
        EXAMPLE_NORAD,
        ["made for a test"],
        ["Values that add up: 1 findings in 1 types of message."],
        [message_type],
        ["len9"] * len(message_type.members),
        fields.fields,
        model_note="Model provider: test-provider. Model: fixed-test-model. Effort: test-effort.",
        decoder_note="No decoder file was written, so no decoder was tested.",
    )
    report = (results / "report.md").read_text(encoding="utf-8")
    assert all(field["name"] in report and field["evidence"] in report for field in fields.fields)
    assert "Type len9: 3 of 9 payload bytes have no identified field" in report
    assert "Only the satellite's team can confirm them" in report
    assert "CC BY-SA 4.0" in report
    assert "no decoder was tested" in report
    assert "Model provider: test-provider. Model: fixed-test-model. Effort: test-effort." in report


def test_time_limit_stops_the_tests_and_says_which_were_not_run(results: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ROSETTA_PIPELINE_MINUTES", "0")
    fields = FieldsFile(EXAMPLE_NORAD, "Test-Sat", [])
    log = Log(EXAMPLE_NORAD, "test")
    columns, notes = match_against_physics(
        [battery_type()], FixedModel([]), "instructions", fields, StatusWriter(EXAMPLE_NORAD), log
    )
    assert columns == [] and fields.fields == []
    assert all(note.startswith("Not run, the time limit of 0 minutes was reached") for note in notes[:3])
    assert notes[3:] == [NOT_BUILT]
