"""The connection to the Claude API, through the official Anthropic SDK.

The key is never printed, logged or put into an error text. The texts of the
SDK's errors are not passed on either, only the kind of error.
"""

from typing import Any

import anthropic

from backend.pipeline.errors import PipelineError
from backend.pipeline.model import Reply

REQUEST_TIMEOUT_SECONDS = 180.0
# Thinking counts towards this limit, so it leaves room for more than the short JSON answer.
MAX_TOKENS = 16000
# The same choice as for Grok: a run has to finish within minutes.
EFFORT = "low"


def make_client(key: str) -> anthropic.Anthropic:
    """The SDK client. It waits and tries again by itself on HTTP 429 and on server errors."""
    return anthropic.Anthropic(api_key=key, timeout=REQUEST_TIMEOUT_SECONDS)


class ClaudeSender:
    """Sends one question to the Claude API and returns the text of the answer.

    `client` is the SDK client. Tests put a stand-in here that has `messages.create`.
    """

    def __init__(self, client: Any, name: str) -> None:
        self._client = client
        self._name = name

    def __call__(self, instructions: str, question: str) -> Reply:
        try:
            message = self._client.messages.create(
                model=self._name,
                max_tokens=MAX_TOKENS,
                system=instructions,
                messages=[{"role": "user", "content": question}],
                output_config={"effort": EFFORT},
            )
        except anthropic.APIStatusError as error:
            raise PipelineError(f"The Claude API answered with HTTP {error.status_code}.") from None
        except anthropic.APIConnectionError as error:
            raise PipelineError(f"The Claude API could not be reached ({type(error).__name__}).") from None
        if message.stop_reason == "refusal":
            raise PipelineError("The Claude model refused to answer.")
        if message.stop_reason == "max_tokens":
            raise PipelineError(f"The answer of the Claude model was cut off at {MAX_TOKENS} tokens.")
        text = "".join(block.text for block in message.content if block.type == "text")
        return Reply(text=text, total_tokens=message.usage.input_tokens + message.usage.output_tokens)
