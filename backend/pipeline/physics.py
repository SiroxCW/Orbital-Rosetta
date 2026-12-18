"""Step 4: runs the physics tests in order and turns what passes into fields."""

import os
import time
from collections.abc import Callable
from dataclasses import dataclass

from backend.pipeline.candidates import MessageType
from backend.pipeline.clocks import DESCRIPTION as CLOCK_DESCRIPTION
from backend.pipeline.clocks import clock_findings
from backend.pipeline.findings import Finding, Judgment, formula_factor, judge, to_field
from backend.pipeline.model import Model
from backend.pipeline.outputs import FieldsFile, Log, StatusWriter
from backend.pipeline.sums import DESCRIPTION as SUM_DESCRIPTION
from backend.pipeline.sums import sum_findings
from backend.pipeline.sunlight import DESCRIPTION as SUNLIGHT_DESCRIPTION
from backend.pipeline.sunlight import lighting_note, sunlight_findings

DEFAULT_MINUTES = 10.0
Explain = Callable[[MessageType, int], str]
# (name shown to the user, what the test looks for, the test, what the log says about each type of message)
TESTS: list[tuple[str, str, Callable[[MessageType], list[Finding]], Explain | None]] = [
    ("values that add up", SUM_DESCRIPTION, sum_findings, None),
    ("values that follow sunlight and shadow", SUNLIGHT_DESCRIPTION, sunlight_findings, lighting_note),
    ("values that count up at a steady rate", CLOCK_DESCRIPTION, clock_findings, None),
]


# Said in every report, so that "no finding" is not read as "tested and absent".
NOT_BUILT = (
    "Not part of this version, so not run: tests for values that follow Earth's magnetic field, for values "
    "that swing once per orbit (temperatures), for restart counters and for values that rise over the South "
    "Atlantic. Stored records are not told apart from live messages."
)


class Deadline:
    """The time limit of a run. When it is reached, testing stops and what was found is kept."""

    def __init__(self) -> None:
        self.minutes = float(os.environ.get("ROSETTA_PIPELINE_MINUTES") or DEFAULT_MINUTES)
        self.end = time.monotonic() + 60 * self.minutes

    def reached(self) -> bool:
        return time.monotonic() >= self.end


@dataclass(frozen=True)
class DecodedColumn:
    """How one column of decoded.csv is computed from the payload of one message type."""

    column: str
    label: str
    offset: int
    kind: str
    factor: float


def without_overlap(findings: list[Finding], taken: dict[str, list[tuple[int, int]]]) -> list[Finding]:
    """The strongest findings first. A finding that claims bytes already taken is left out."""
    accepted = []
    for finding in sorted(findings, key=lambda finding: -finding.strength):
        spans = taken.setdefault(finding.message_type.label, [])
        claimed = [(reading.candidate.offset, reading.candidate.end) for reading in finding.readings]
        if any(start < end and other_start < stop for start, stop in claimed for other_start, end in spans):
            continue
        spans += claimed
        accepted.append(finding)
    return accepted


def run_test(
    test: Callable[[MessageType], list[Finding]], explain: Explain | None, types: list[MessageType], log: Log
) -> list[Finding]:
    """The findings of one test in all types. Where the test can explain itself, the log gets a line per type."""
    findings = []
    for message_type in types:
        found = test(message_type)
        if explain is not None:
            log.note(explain(message_type, len(found)))
        findings += found
    return findings


def add_fields(
    findings: list[Finding],
    judgments: dict[tuple[int, str], Judgment],
    model_name: str,
    fields: FieldsFile,
    columns: set[str],
    log: Log,
) -> list[DecodedColumn]:
    decoded = []
    for index, finding in enumerate(findings):
        for reading in finding.readings:
            field = to_field(finding, reading, judgments.get((index, reading.role)), model_name, columns)
            fields.add(field)
            decoded.append(
                DecodedColumn(
                    column=field["columns"][0],
                    label=finding.message_type.label,
                    offset=field["offset"],
                    kind=field["type"],
                    factor=formula_factor(field["formula"]) or 1.0,
                )
            )
            log.note(
                f"Field added: {field['name']} ({field['type']} at offset {field['offset']} of "
                f"{finding.message_type.label}, confidence {field['confidence']}). {field['evidence']}"
            )
    return decoded


def match_against_physics(
    types: list[MessageType], model: Model, instructions: str, fields: FieldsFile, status: StatusWriter, log: Log
) -> tuple[list[DecodedColumn], list[str]]:
    """Runs every test on every message type. Each confirmed field is written to fields.json at once.

    Returns the columns for decoded.csv and one sentence per test for the report.
    """
    log.step(4)
    deadline = Deadline()
    taken: dict[str, list[tuple[int, int]]] = {}
    columns: set[str] = set()
    decoded: list[DecodedColumn] = []
    test_notes: list[str] = []
    for name, description, test, explain in TESTS:
        if deadline.reached():
            test_notes.append(f"Not run, the time limit of {deadline.minutes:g} minutes was reached: {name}.")
            log.note(test_notes[-1])
            continue
        status.running(4, f"Testing {len(types)} types of message for {name}.")
        findings = without_overlap(run_test(test, explain, types, log), taken)
        test_notes.append(f"{name.capitalize()}: {len(findings)} findings in {len(types)} types of message.")
        log.note(test_notes[-1])
        if not findings:
            continue
        status.running(4, f"Model {model.name} is naming {len(findings)} findings of the test for {name}.")
        judgments, problems = judge(findings, description, model, instructions)
        if problems:
            log.note(
                f"Parts of the model's answer did not have the agreed form, also when asked a second time: "
                f"{'; '.join(problems)}. Readings without a usable answer are kept with their meaning unknown."
            )
        if not judgments:
            log.note("The model gave no usable names. These findings are kept with their meaning unknown.")
        decoded += add_fields(findings, judgments, model.name, fields, columns, log)
    return decoded, [*test_notes, NOT_BUILT]
