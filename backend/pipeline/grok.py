"""The connection to the Grok model.

The model is asked for judgments only, and always answers with one JSON
object. Key and model name come from config.json in the repository root. The
key is never printed, logged or put into an error text.
"""

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from backend.pipeline.errors import PipelineError
from backend.pipeline.inputs import REPO_ROOT

API_URL = "https://api.x.ai/v1/chat/completions"
CONFIG_PATH = REPO_ROOT / "config.json"
REQUEST_TIMEOUT_SECONDS = 180
# Waiting times after "too many requests" (HTTP 429) before the next try.
BACKOFF_SECONDS = (5, 20, 60)
MAX_REQUESTS_PER_RUN = 40
# Measured on 18 December 2026: the same judgment took about 25 s with "low"
# and 60 to 140 s without it. A run has to finish within minutes.
REASONING_EFFORT = "low"


@dataclass(frozen=True)
class Answer:
    data: dict[str, Any]
    total_tokens: int | None


class Model(Protocol):
    """What the pipeline needs from a model. Tests put a fixed answer here."""

    name: str

    def ask(self, instructions: str, question: str) -> Answer:
        """Sends one question and returns the JSON object the model answered with."""


def read_config(path: Path = CONFIG_PATH) -> tuple[str, str]:
    """The Grok key and the model name."""
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        raise PipelineError(f"{path.name} does not exist, so the Grok model cannot be reached.") from None
    except ValueError:
        raise PipelineError(f"{path.name} is not valid JSON.") from None
    values = [config.get(key) if isinstance(config, dict) else None for key in ("grok", "grok_model")]
    if not all(isinstance(value, str) and value.strip() for value in values):
        raise PipelineError(f"{path.name} needs the keys grok and grok_model.")
    return values[0].strip(), values[1].strip()


class GrokModel:
    """Asks the Grok API. Counts its requests, so one run cannot spend without limit."""

    def __init__(self, key: str, name: str) -> None:
        self._key = key
        self.name = name
        self.requests = 0

    @classmethod
    def from_config(cls) -> "GrokModel":
        return cls(*read_config())

    def ask(self, instructions: str, question: str) -> Answer:
        if self.requests >= MAX_REQUESTS_PER_RUN:
            raise PipelineError(f"The limit of {MAX_REQUESTS_PER_RUN} model requests per run is reached.")
        self.requests += 1
        reply = self._post(
            {
                "model": self.name,
                "messages": [
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": question},
                ],
                "response_format": {"type": "json_object"},
                "reasoning_effort": REASONING_EFFORT,
            }
        )
        return Answer(data=answer_object(reply), total_tokens=(reply.get("usage") or {}).get("total_tokens"))

    def _post(self, body: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(
            API_URL,
            data=json.dumps(body).encode("utf-8"),
            headers={"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"},
        )
        for wait in (*BACKOFF_SECONDS, None):
            try:
                with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
                    return json.load(response)
            except urllib.error.HTTPError as error:
                if error.code != 429 or wait is None:
                    raise PipelineError(f"The Grok API answered with HTTP {error.code}.") from None
                time.sleep(wait)
            except (urllib.error.URLError, TimeoutError, ValueError) as error:
                raise PipelineError(f"The Grok API could not be reached ({type(error).__name__}).") from None
        raise AssertionError("unreachable: the last try either returns or raises")


def answer_object(reply: dict[str, Any]) -> dict[str, Any]:
    """The JSON object inside the model's reply."""
    try:
        data = json.loads(reply["choices"][0]["message"]["content"])
    except (KeyError, IndexError, TypeError, ValueError):
        raise PipelineError("The Grok model did not answer with JSON.") from None
    if not isinstance(data, dict):
        raise PipelineError("The Grok model did not answer with a JSON object.")
    return data
