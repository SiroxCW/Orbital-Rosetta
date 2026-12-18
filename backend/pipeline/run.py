"""Runs the steps of the pipeline in order and keeps status.json and log.md up to date."""

import sys
import traceback
from collections import Counter
from collections.abc import Callable

from backend.pipeline.errors import PipelineError
from backend.pipeline.grok import GrokModel, Model
from backend.pipeline.inputs import Message, read_messages
from backend.pipeline.outputs import Log, StatusWriter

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
    status.running(1, "Asking the Grok model whether it is reachable.")
    answer = model.ask(MODEL_INSTRUCTIONS, 'This is an access test. Answer with {"access": "ok"}.')
    if answer.data.get("access") != "ok":
        raise PipelineError("The Grok model did not pass the access test.")
    tokens = "" if answer.total_tokens is None else f" ({answer.total_tokens} tokens)"
    log.note(f"Model {model.name} is reachable{tokens}. It has judged nothing yet.")


def run_steps(norad: int, check_only: bool, make_model: Callable[[], Model], status: StatusWriter) -> None:
    log = Log(norad, "feasibility check" if check_only else "full run")
    load_data(norad, status, log)
    check_model_access(make_model(), status, log)
    raise PipelineError("Step 2 (check feasibility) is not built yet.")


def run(norad: int, check_only: bool, make_model: Callable[[], Model] = GrokModel.from_config) -> int:
    """Runs the pipeline for one satellite and returns the exit code."""
    status = StatusWriter(norad)
    try:
        run_steps(norad, check_only, make_model, status)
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
