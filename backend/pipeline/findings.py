"""Step 4, shared by all physics tests: from a passed test to an entry in fields.json.

A finding is a reading of some bytes that passed a test run by code. The
model may then name it. It cannot add a field of its own, and the evidence
text is built from the measured numbers.
"""

import json
import math
import re
from dataclasses import dataclass
from typing import Any

from backend.pipeline.candidates import Candidate, MessageType
from backend.pipeline.message_types import has_no_header
from backend.pipeline.model import Model

FORMULA = re.compile(r"raw(?: ([*/]) (\d+(?:\.\d+)?))?")
CONFIDENCES = ("high", "medium", "low")
MAX_NAME_LENGTH = 60
MAX_UNIT_LENGTH = 12
MAX_NOTE_LENGTH = 90

QUESTION = """\
Code ran a physics test on undocumented satellite telemetry. The findings below passed it.
Name each reading, if the measurements support a name.

The test: {test_description}

Rules:
- Use only what the measurements show. A wrong name is worse than no name.
- "name": plain words, at most {max_name} characters, for example "battery pack voltage" or
  "solar panel current". Name at the
  level the measurements support. When the exact meaning is open, a general name that is certainly
  true is right, for example "seconds counter (clock or uptime)" or "value that is higher in
  sunlight". Say which part of the satellite only when the measurements show it. Set "name" to null
  only when not even a general name is supported.
- "unit" (at most {max_unit} characters) and "formula": the raw number is what was measured. Give a unit only when the range of the
  raw numbers makes it plausible, and then say so in "note". Otherwise use "unit": "raw" and
  "formula": "raw". Allowed formulas: "raw", "raw * <number>", "raw / <number>".
- "confidence": "high", "medium" or "low". "high" only when the test leaves no other reading.
- "note": at most one short sentence on what is still open, or "".

Findings:
{findings}

Answer with this JSON object:
{{"findings": [{{"id": <id>, "reason": "one plain sentence",
   "readings": [{{"role": "<role>", "name": "<name>" or null, "unit": "...", "formula": "...",
                 "confidence": "...", "note": "..."}}]}}]}}
"""


@dataclass(frozen=True)
class Reading:
    """One candidate inside a finding, with the part it plays in the test."""

    role: str
    candidate: Candidate
    # What code measured about this reading and why it counts as evidence, as one sentence.
    evidence: str


@dataclass(frozen=True)
class Finding:
    test: str
    message_type: MessageType
    readings: list[Reading]
    # The numbers shown to the model.
    measured: dict[str, Any]
    # How strongly the test passed. Used to choose between findings that claim the same bytes.
    strength: float
    # `yes`, `partly` or `no`: is the evidence free of anything fitted to this same value?
    independent: str
    # The highest confidence this test can support, whatever the model answers.
    confidence_limit: str = "high"


@dataclass(frozen=True)
class Judgment:
    name: str | None
    unit: str
    formula: str
    confidence: str
    reason: str


def formula_factor(formula: str) -> float | None:
    """The number a raw value is multiplied with, or None when the formula is not allowed."""
    match = FORMULA.fullmatch(formula)
    if match is None:
        return None
    if match.group(1) is None:
        return 1.0
    number = float(match.group(2))
    if not math.isfinite(number) or number == 0:
        return None
    factor = number if match.group(1) == "*" else 1 / number
    return factor if math.isfinite(factor) and factor != 0 else None


def describe(index: int, finding: Finding) -> dict[str, Any]:
    return {
        "id": index,
        "message_type": finding.message_type.label,
        "messages": len(finding.message_type.members),
        "measured": finding.measured,
        "readings": [
            {
                "role": reading.role,
                "offset": reading.candidate.offset,
                "type": reading.candidate.kind,
                "low_1st_percentile": reading.candidate.low,
                "high_99th_percentile": reading.candidate.high,
                "distinct_values": reading.candidate.distinct,
            }
            for reading in finding.readings
        ],
    }


def reading_problem(answer: Any, roles: set[str]) -> str | None:
    """What is wrong with the form of the model's answer for one reading, or None when it is usable."""
    if not isinstance(answer, dict):
        return "the role is not one of the finding"
    role = answer.get("role")
    if not isinstance(role, str) or role not in roles:
        return "the role is not one of the finding"
    name, unit, formula = answer.get("name"), answer.get("unit"), answer.get("formula")
    if name is not None and not (isinstance(name, str) and name.strip()):
        return "name must be a text or null"
    if name is not None and len(name.strip()) > MAX_NAME_LENGTH:
        return f"name is longer than {MAX_NAME_LENGTH} characters"
    if not isinstance(unit, str) or len(unit) > MAX_UNIT_LENGTH:
        return f"unit must be a text of at most {MAX_UNIT_LENGTH} characters"
    if not isinstance(formula, str) or formula_factor(formula) is None:
        return 'formula must be "raw", "raw * <number>" or "raw / <number>"'
    if answer.get("confidence") not in CONFIDENCES:
        return 'confidence must be "high", "medium" or "low"'
    if not isinstance(answer.get("note", ""), str):
        return "note must be a text"
    return None


def checked_reading(answer: dict[str, Any], reason: str) -> Judgment:
    """The judgment in an answer that `reading_problem` found usable."""
    note = " ".join(answer.get("note", "").split())[:MAX_NOTE_LENGTH].strip("() ")
    unit = answer["unit"].strip()
    return Judgment(
        name=None if answer["name"] is None else " ".join(answer["name"].split()),
        unit="" if unit.lower() == "raw" else unit,
        formula=answer["formula"],
        confidence=f"{answer['confidence']} ({note})" if note else answer["confidence"],
        reason=reason,
    )


def checked_judgments(
    data: dict[str, Any], findings: list[Finding]
) -> tuple[dict[tuple[int, str], Judgment], list[str]]:
    """(finding id, role) -> judgment for every usable part of the answer, and what was wrong with the rest."""
    answers = data.get("findings")
    if not isinstance(answers, list):
        return {}, ['the answer has no list "findings"']
    if findings and not answers:
        return {}, ['the list "findings" is empty']
    judgments: dict[tuple[int, str], Judgment] = {}
    problems: list[str] = []
    for answer in answers:
        index = answer.get("id") if isinstance(answer, dict) else None
        if type(index) is not int or not 0 <= index < len(findings):
            problems.append(f"finding id {index!r} does not exist")
            continue
        reason, readings = answer.get("reason"), answer.get("readings")
        if not isinstance(reason, str) or not isinstance(readings, list):
            problems.append(f"finding {index} has no reason or no readings")
            continue
        roles = {reading.role for reading in findings[index].readings}
        for reading_answer in readings:
            problem = reading_problem(reading_answer, roles)
            if problem is None:
                judgments[(index, reading_answer["role"])] = checked_reading(reading_answer, " ".join(reason.split()))
            else:
                problems.append(f"finding {index}: {problem}")
    return judgments, problems


def judge(
    findings: list[Finding], test_description: str, model: Model, instructions: str
) -> tuple[dict[tuple[int, str], Judgment], list[str]]:
    """Asks the model to name the findings, and a second time when parts of its answer have a wrong form.

    Returns the usable judgments and what was still wrong in the last answer. A reading without a
    usable judgment stays unnamed.
    """
    described = json.dumps([describe(index, finding) for index, finding in enumerate(findings)], indent=1)
    question = QUESTION.format(
        test_description=test_description, findings=described, max_name=MAX_NAME_LENGTH, max_unit=MAX_UNIT_LENGTH
    )
    judgments, problems = checked_judgments(model.ask(instructions, question).data, findings)
    if not problems:
        return judgments, []
    again = f"{question}\nYour last answer could not be used: {'; '.join(problems)}. Answer again for all findings."
    second, problems = checked_judgments(model.ask(instructions, again).data, findings)
    return judgments | second, problems


def limited(confidence: str, limit: str) -> str:
    """The model's confidence with its note, lowered to the limit of the test when it lies above."""
    level, _, note = confidence.partition(" ")
    if CONFIDENCES.index(level) >= CONFIDENCES.index(limit):
        return confidence
    return f"{limit} {note}".strip()


def column_name(name: str, unit: str, taken: set[str]) -> str:
    """A column for decoded.csv: lower case letters, digits and `_`, ending with the unit, not used before."""
    words = re.sub(r"[^a-z0-9]+", "_", f"{name} {unit}".lower()).strip("_")
    base = words if words and words[0].isalpha() else f"value_{words}".strip("_")
    column, number = base, 2
    while column in taken:
        column, number = f"{base}_{number}", number + 1
    taken.add(column)
    return column


def strongest_without_overlap(findings: list[Finding]) -> list[Finding]:
    """One finding per group of bytes: the same bytes can pass as multiple overlapping readings."""
    kept: list[Finding] = []
    for finding in sorted(findings, key=lambda finding: -finding.strength):
        candidate = finding.readings[0].candidate
        if not any(candidate.overlaps(other.readings[0].candidate) for other in kept):
            kept.append(finding)
    return kept


def to_field(finding: Finding, reading: Reading, judgment: Judgment | None, model_name: str, taken: set[str]) -> dict[str, Any]:
    """One entry of fields.json. Without a usable judgment the meaning stays unknown."""
    candidate, message_type = reading.candidate, finding.message_type
    start = "the whole message, which has no radio header" if has_no_header(message_type.label) else "starts after the radio header"
    record = f"{message_type.label} payload ({message_type.length} B, {start})"
    if judgment is None or judgment.name is None:
        name = f"{reading.role} at offset {candidate.offset} (meaning unknown)"
        unit, formula, confidence = "", "raw", "none"
        evidence = reading.evidence
        if judgment is not None:
            evidence += f" Model {model_name} gave it no name: {judgment.reason}"
        column = column_name(f"{message_type.label} offset {candidate.offset} raw", "", taken)
    else:
        name, unit, formula = judgment.name, judgment.unit, judgment.formula
        confidence = limited(judgment.confidence, finding.confidence_limit)
        evidence = f"{reading.evidence} Named by model {model_name}: {judgment.reason}"
        column = column_name(name, unit, taken)
    return {
        "record": record,
        "offset": candidate.offset,
        "type": candidate.kind,
        "name": name,
        "unit": unit,
        "formula": formula,
        "confidence": confidence,
        "evidence": evidence,
        "plot": "",
        "columns": [column],
        "independent": finding.independent,
    }
