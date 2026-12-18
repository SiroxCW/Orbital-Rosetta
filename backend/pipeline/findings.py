"""Step 4, shared by all physics tests: from a passed test to an entry in fields.json.

A finding is a reading of some bytes that passed a test run by code. The
model may then name it. It cannot add a field of its own, and the evidence
text is built from the measured numbers.
"""

import json
import re
from dataclasses import dataclass
from typing import Any

from backend.pipeline.candidates import Candidate, MessageType
from backend.pipeline.grok import Model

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
- "name": plain words, for example "battery pack voltage" or "solar panel current". Name at the
  level the measurements support. When the exact meaning is open, a general name that is certainly
  true is right, for example "seconds counter (clock or uptime)" or "value that is higher in
  sunlight". Say which part of the satellite only when the measurements show it. Set "name" to null
  only when not even a general name is supported.
- "unit" and "formula": the raw number is what was measured. Give a unit only when the range of the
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
    if number == 0:
        return None
    return number if match.group(1) == "*" else 1 / number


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


def checked_reading(answer: Any, reason: str) -> Judgment | None:
    if not isinstance(answer, dict):
        return None
    name, unit, formula = answer.get("name"), answer.get("unit"), answer.get("formula")
    confidence, note = answer.get("confidence"), answer.get("note", "")
    if name is not None and not (isinstance(name, str) and 0 < len(name.strip()) <= MAX_NAME_LENGTH):
        return None
    if not isinstance(unit, str) or len(unit) > MAX_UNIT_LENGTH or not isinstance(formula, str):
        return None
    if formula_factor(formula) is None or confidence not in CONFIDENCES or not isinstance(note, str):
        return None
    note = " ".join(note.split())[:MAX_NOTE_LENGTH].strip("() ")
    return Judgment(
        name=None if name is None else " ".join(name.split()),
        unit="" if unit == "raw" else unit,
        formula=formula,
        confidence=f"{confidence} ({note})" if note else confidence,
        reason=reason,
    )


def checked_judgments(data: dict[str, Any], findings: list[Finding]) -> dict[tuple[int, str], Judgment] | None:
    """(finding id, role) -> judgment, or None when the answer does not have the agreed form."""
    answers = data.get("findings")
    if not isinstance(answers, list):
        return None
    judgments: dict[tuple[int, str], Judgment] = {}
    for answer in answers:
        if not isinstance(answer, dict) or not isinstance(answer.get("readings"), list):
            return None
        index, reason = answer.get("id"), answer.get("reason")
        if not isinstance(index, int) or not 0 <= index < len(findings) or not isinstance(reason, str):
            return None
        roles = {reading.role for reading in findings[index].readings}
        for reading_answer in answer["readings"]:
            judgment = checked_reading(reading_answer, " ".join(reason.split()))
            if judgment is None or reading_answer.get("role") not in roles:
                return None
            judgments[(index, reading_answer["role"])] = judgment
    return judgments


def judge(
    findings: list[Finding], test_description: str, model: Model, instructions: str
) -> dict[tuple[int, str], Judgment]:
    """Asks the model to name the findings. Readings it does not name, or names in a wrong form, stay unnamed."""
    described = json.dumps([describe(index, finding) for index, finding in enumerate(findings)], indent=1)
    question = QUESTION.format(test_description=test_description, findings=described)
    for _ in range(2):
        judgments = checked_judgments(model.ask(instructions, question).data, findings)
        if judgments is not None:
            return judgments
    return {}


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


def to_field(finding: Finding, reading: Reading, judgment: Judgment | None, model_name: str, taken: set[str]) -> dict:
    """One entry of fields.json. Without a usable judgment the meaning stays unknown."""
    candidate, message_type = reading.candidate, finding.message_type
    record = f"{message_type.label} payload ({message_type.length} B, starts after the radio header)"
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
