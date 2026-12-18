"""Runs the steps of the pipeline in order and keeps status.json and log.md up to date."""

import sys
import traceback
from collections import Counter
from collections.abc import Callable
from functools import partial

from backend.pipeline.decoded import decoded_values, write_decoded
from backend.pipeline.decoder_check import FAILED, NOT_TESTED, DecoderTest, check_decoder
from backend.pipeline.errors import PipelineError
from backend.pipeline.feasibility import (
    MIN_MESSAGES,
    NOT_DECODABLE,
    Verdict,
    fixed_limit_verdict,
    measure,
    model_verdict,
)
from backend.pipeline.inputs import Message, read_messages, read_satellite_name
from backend.pipeline.message_types import has_no_header
from backend.pipeline.ksy import TypeLayout, decoder_id, ksy_text, type_layouts
from backend.pipeline.model import Model, model_note
from backend.pipeline.outputs import FieldsFile, Log, StatusWriter, results_folder, write_text
from backend.pipeline.physics import DecodedColumn, match_against_physics
from backend.pipeline.providers import model_from_config
from backend.pipeline.report import write_report
from backend.pipeline.sorting import Sorted, sort_messages

MODEL_INSTRUCTIONS = (
    "You are the judging part of a pipeline that works out the format of undocumented satellite "
    "telemetry. Code does all measuring. You judge the measured results. "
    "Answer with one JSON object and nothing else."
)
NO_DECODER = "No field was identified, so no decoder file was written and no decoder was tested."
NO_DECODER_WITHOUT_HEADER = (
    "No decoder file was written and no decoder was tested: every identified field lies in messages without "
    "a radio header, and the decoder file cannot describe such messages yet."
)
TEST_PENDING = "decoder.ksy was written. Its test (step 6) had not ended when this report was made."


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
    log.note(model_note(model))
    status.running(1, f"Asking model {model.name} whether it is reachable.")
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
        status.running(2, f"Model {model.name} is judging the measurements.")
        verdict, reason = model_verdict(measured, model, MODEL_INSTRUCTIONS)
        log.note(f"Reason given by the model: {reason}")
    log.note(f"Verdict: {verdict.state} (decided by {verdict.decided_by}). {verdict.message}")
    return verdict


def satellite_name(norad: int, log: Log) -> str:
    """The name for fields.json and the report. It goes into no question to the model."""
    name = read_satellite_name(norad)
    if name is None:
        log.note(f"meta.json is missing or holds no name. The satellite is called NORAD {norad} in the results.")
        return f"NORAD {norad}"
    return name


def fields_without_header(columns: list[DecodedColumn]) -> int:
    return sum(has_no_header(column.label) for column in columns)


def no_decoder_note(columns: list[DecodedColumn]) -> str:
    return NO_DECODER_WITHOUT_HEADER if fields_without_header(columns) else NO_DECODER


def left_out_note(columns: list[DecodedColumn]) -> str:
    """Said after every note about the decoder file when some fields are not in it. Empty when all are."""
    left_out = fields_without_header(columns)
    if not left_out:
        return ""
    return (
        f" {left_out} identified fields lie in messages without a radio header. The decoder file cannot describe "
        "such messages yet, so these fields are not in it and were not part of its test."
    )


def remove_old_results(norad: int) -> None:
    """A new full run starts clean, so files of an older run are never mixed with new ones."""
    for name in ("decoded.csv", "report.md", "decoder.ksy"):
        (results_folder(norad) / name).unlink(missing_ok=True)


def write_outputs(
    norad: int,
    sorted_messages: Sorted,
    columns: list[DecodedColumn],
    fields: FieldsFile,
    report: Callable[..., None],
    status: StatusWriter,
    log: Log,
) -> list[TypeLayout]:
    """Writes decoded.csv, decoder.ksy and a first report.md. Returns what the decoder file describes."""
    status.running(5, "Writing the decoded values of all messages, the decoder file and the report.")
    log.step(5)
    folder = results_folder(norad)
    values = decoded_values(sorted_messages.parsed, sorted_messages.labels, columns)
    write_decoded(folder / "decoded.csv", sorted_messages.parsed, sorted_messages.labels, values)
    log.note(f"Wrote decoded.csv with {len(sorted_messages.parsed)} rows and {len(fields.fields)} identified fields.")
    layouts = type_layouts(sorted_messages.parsed, sorted_messages.labels, sorted_messages.markers, columns)
    if layouts:
        write_text(folder / "decoder.ksy", ksy_text(norad, fields.satellite, layouts, fields.fields))
        in_decoder = len(columns) - fields_without_header(columns)
        log.note(
            f"Wrote decoder.ksy with {in_decoder} fields in {len(layouts)} types of message. It is not tested yet."
            f"{left_out_note(columns)}"
        )
    report(decoder_note=TEST_PENDING + left_out_note(columns) if layouts else no_decoder_note(columns))
    log.note("Wrote report.md.")
    return layouts


def run_decoder_test(
    norad: int,
    sorted_messages: Sorted,
    columns: list[DecodedColumn],
    layouts: list[TypeLayout],
    report: Callable[..., None],
    status: StatusWriter,
    log: Log,
) -> DecoderTest:
    """Step 6. A decoder that fails its test is removed, and the report says how the test ended."""
    status.running(6, "Compiling the decoder file and running it on all messages.")
    log.step(6)
    folder = results_folder(norad)
    if not layouts:
        result = DecoderTest(NOT_TESTED, no_decoder_note(columns))
    else:
        tested = check_decoder(
            folder / "decoder.ksy", decoder_id(norad), folder / "decoded.csv", sorted_messages.parsed, layouts
        )
        result = DecoderTest(tested.state, tested.summary + left_out_note(columns))
    if result.state == FAILED:
        (folder / "decoder.ksy").unlink()
    log.note(result.summary)
    report(decoder_note=result.summary)
    return result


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
    fields = FieldsFile(norad, satellite_name(norad, log), sorted_messages.layout_notes)
    columns, test_notes = match_against_physics(sorted_messages.types, model, MODEL_INSTRUCTIONS, fields, status, log)
    report = partial(
        write_report,
        results_folder(norad) / "report.md",
        fields.satellite,
        norad,
        sorted_messages.layout_notes,
        test_notes,
        sorted_messages.types,
        sorted_messages.labels,
        fields.fields,
        model_note(model),
    )
    layouts = write_outputs(norad, sorted_messages, columns, fields, report, status, log)
    decoder = run_decoder_test(norad, sorted_messages, columns, layouts, report, status, log)
    status.finish(
        "decoded",
        f"The run finished: {len(fields.fields)} fields identified in {len(messages)} messages. "
        f"Decoder test: {decoder.state}.",
    )


def run(
    norad: int,
    check_only: bool,
    make_model: Callable[[], Model] = model_from_config,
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
    except KeyboardInterrupt:
        # Ctrl-C, or the stop signal that the command turns into it. Without
        # this the status would stay `running` forever as well.
        return fail(status, "The run was stopped from outside before it finished.")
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
