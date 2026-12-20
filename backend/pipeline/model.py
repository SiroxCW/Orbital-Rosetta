"""The one way in which the pipeline asks a model.

Every question of the pipeline goes through `ProviderModel.ask`. The steps
see a provider name, a model name and `ask`. They do not know which API is
behind it, and both providers get the same instructions and questions.

The model is asked for judgments only, and always answers with one JSON
object.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from backend.pipeline.errors import PipelineError

MAX_REQUESTS_PER_RUN = 40


@dataclass(frozen=True)
class Answer:
    data: dict[str, Any]
    total_tokens: int | None


@dataclass(frozen=True)
class Reply:
    """What a provider returns for one question: the text of the model and the tokens it cost."""

    text: str
    total_tokens: int | None


class Model(Protocol):
    """What the pipeline needs from a model. Tests put a fixed answer here."""

    provider: str
    name: str
    # How hard the model is asked to think, in words for the log and the report.
    effort: str

    def ask(self, instructions: str, question: str) -> Answer:
        """Sends one question and returns the JSON object the model answered with."""


def model_note(model: Model) -> str:
    """One line for log.md and report.md: who judged in this run."""
    return f"Model provider: {model.provider}. Model: {model.name}. Effort: {model.effort}."


def json_object(text: str) -> dict[str, Any]:
    """The JSON object in the text of a model. A code fence or a sentence around it is ignored."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end < start:
        raise PipelineError("The model did not answer with JSON.")
    try:
        data = json.loads(text[start : end + 1])
    except ValueError:
        raise PipelineError("The model did not answer with JSON.") from None
    if not isinstance(data, dict):
        raise PipelineError("The model did not answer with a JSON object.")
    return data


class ProviderModel:
    """Asks the chosen provider. Counts its requests, so one run cannot spend without limit."""

    def __init__(self, provider: str, name: str, effort: str, send: Callable[[str, str], Reply]) -> None:
        self.provider = provider
        self.name = name
        self.effort = effort
        self._send = send
        self.requests = 0

    def ask(self, instructions: str, question: str) -> Answer:
        if self.requests >= MAX_REQUESTS_PER_RUN:
            raise PipelineError(f"The limit of {MAX_REQUESTS_PER_RUN} model requests per run is reached.")
        self.requests += 1
        reply = self._send(instructions, question)
        return Answer(data=json_object(reply.text), total_tokens=reply.total_tokens)
