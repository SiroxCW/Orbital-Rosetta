"""Runs the steps of the pipeline in order and keeps status.json and log.md up to date."""

import sys
import traceback
from collections import Counter
from collections.abc import Callable

from backend.pipeline.decoded import decoded_values, write_decoded
from backend.pipeline.errors import PipelineError
from backend.pipeline.feasibility import (
    MIN_MESSAGES,
    NOT_DECODABLE,
    Verdict,
    fixed_limit_verdict,
    measure,
    model_verdict,
)
from backend.pipeline.grok import GrokModel, Model
from backend.pipeline.inputs import Message, read_messages, read_satellite_name
from backend.pipeline.outputs import FieldsFile, Log, StatusWriter, results_folder
from backend.pipeline.physics import DecodedColumn, match_against_physics
from backend.pipeline.report import write_report
from backend.pipeline.sorting import Sorted, sort_messages

MODEL_INSTRUCTIONS = (
    "You are the judging part of a pipeline that works out the format of undocumented satellite "
    "telemetry. Code does all measuring. You judge the measured results. "
    "Answer with one JSON object and nothing else."
)


def load_data(norad: int, status: StatusWriter, log: Log) -> list[Message]:
    status.running(1, "Reading the messages and their orbit context.")
    log.step(1)
    messages = read_messages(norad)
    if not messages:
        raise PipelineError("frames.csv holds no messages.")
    times = [message.frame_utc for message in messages]
    stations = Counter(message.observer for message in messages)
    trusted = sum(message.time_trusted for message in messages)
    log.note(
        f"Read {len(messages)} messages from {len(stations)} stations, "
        f"received between {min(times):%Y-%m-%d %H:%M:%S} and {max(times):%Y-%m-%d %H:%M:%S} UTC."
    )
    log.note(
        f"{trusted} messages have a receive time that fits the orbit (time_quality ok or fixed). "
        f"The other {len(messages) - trusted} stay out of everything that depends on time."
    )
    return messages


def check_model_access(model: Model, status: StatusWriter, log: Log) -> None:
    """Stops the run early when the key, the model name or the connection is wrong.

    Any JSON object passes. The model sometimes declines this question because it holds no
    measurements, and such an answer shows access just as well. `ask` raises on everything else.
    """
    status.running(1, "Asking the Grok model whether it is reachable.")
    answer = model.ask(MODEL_INSTRUCTIONS, 'This is an access test. Answer with {"access": "ok"}.')
    tokens = "" if answer.total_tokens is None else f" ({answer.total_tokens} tokens)"
    log.note(f"Model {model.name} is reachable{tokens}. It has judged nothing yet.")


def check_feasibility(
    messages: list[Message], model: Model, min_messages: int, status: StatusWriter, log: Log
) -> Verdict:
    status.running(2, "Measuring whether the messages are random noise, plain text or structured data.")
    log.step(2)
    measured = measure(messages)
    log.note(
        f"{measured.messages} messages, {measured.distinct_messages} distinct, "
        f"{measured.with_radio_header} with an AX.25 radio header, {measured.text_messages} plain text. "
        f"With a trustworthy receive time: {measured.sunlit} in sunlight, {measured.eclipse} in shadow."
    )
    log.note(
        f"Bytes after the radio header: {measured.body_entropy_bits} bits of entropy per byte (8.0 is random), "
        f"compression ratio {measured.compression_ratio} (1.0 is random)."
    )
    for group in measured.length_groups:
        log.note(
            f"Body length {group.body_length} B: {group.messages} messages, {group.distinct} distinct, "
            f"{group.steady_position_share:.0%} of the byte positions are steady, "
            f"compression ratio {group.compression_ratio}."
        )
    verdict = fixed_limit_verdict(measured, min_messages)
    if verdict is None:
        status.running(2, "The Grok model is judging the measurements.")
        verdict, reason = model_verdict(measured, model, MODEL_INSTRUCTIONS)
        log.note(f"Reason given by the model: {reason}")
    log.note(f"Verdict: {verdict.state} (decided by {verdict.decided_by}). {verdict.message}")
    return verdict


def remove_old_results(norad: int) -> None:
    """A new full run starts clean, so files of an older run are never mixed with new ones."""
    for name in ("decoded.csv", "report.md", "decoder.ksy"):
        (results_folder(norad) / name).unlink(missing_ok=True)


def write_outputs(
    norad: int,
    sorted_messages: Sorted,
    columns: list[DecodedColumn],
    test_notes: list[str],
    fields: FieldsFile,
    status: StatusWriter,
    log: Log,
) -> None:
    status.running(5, "Writing the decoded values of all messages and the report.")
    log.step(5)
    folder = results_folder(norad)
    values = decoded_values(sorted_messages.parsed, sorted_messages.labels, columns)
    write_decoded(folder / "decoded.csv", sorted_messages.parsed, sorted_messages.labels, values)
    log.note(f"Wrote decoded.csv with {len(sorted_messages.parsed)} rows and {len(fields.fields)} identified fields.")
    write_report(
        folder / "report.md",
        fields.satellite,
        norad,
        sorted_messages.layout_notes,
        test_notes,
        sorted_messages.types,
        sorted_messages.labels,
        fields.fields,
    )
    log.note("Wrote report.md. No decoder file was written, so step 6 (test decoder) did not run.")


def run_steps(
    norad: int, check_only: bool, make_model: Callable[[], Model], min_messages: int, status: StatusWriter
) -> None:
    log = Log(norad, "feasibility check" if check_only else "full run")
    messages = load_data(norad, status, log)
    model = make_model()
    check_model_access(model, status, log)
    verdict = check_feasibility(messages, model, min_messages, status, log)
    if verdict.state == NOT_DECODABLE or check_only:
        status.finish(verdict.state, verdict.message)
        return
    remove_old_results(norad)
    sorted_messages = sort_messages(messages, model, MODEL_INSTRUCTIONS, status, log)
    fields = FieldsFile(norad, read_satellite_name(norad), sorted_messages.layout_notes)
    columns, test_notes = match_against_physics(sorted_messages.types, model, MODEL_INSTRUCTIONS, fields, status, log)
    write_outputs(norad, sorted_messages, columns, test_notes, fields, status, log)
    status.finish("decoded", f"The run finished: {len(fields.fields)} fields identified in {len(messages)} messages.")


def run(
    norad: int,
    check_only: bool,
    make_model: Callable[[], Model] = GrokModel.from_config,
    min_messages: int = MIN_MESSAGES,
) -> int:
    """Runs the pipeline for one satellite and returns the exit code.

    `min_messages` is lowered only by tests, so that the small example data
    can pass through every step.
    """
    status = StatusWriter(norad)
    try:
        run_steps(norad, check_only, make_model, min_messages, status)
    except PipelineError as error:
        return fail(status, str(error))
    except Exception as error:
        # A fault in the pipeline itself. Without this the status would stay
        # `running` forever and the start page would wait for nothing.
        traceback.print_exc()
        return fail(status, f"Internal error ({type(error).__name__}).")
    return 0


def fail(status: StatusWriter, reason: str) -> int:
    status.finish("failed", f"The decoding pipeline stopped: {reason}")
    print(f"pipeline: {reason}", file=sys.stderr)
    return 1
