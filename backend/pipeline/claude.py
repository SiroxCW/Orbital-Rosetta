"""The connection to the Claude API, through the official Anthropic SDK.

The key is never printed, logged or put into an error text. The texts of the
SDK's errors are not passed on either, only the kind of error.
"""

from typing import Any

import anthropic

from backend.pipeline.errors import PipelineError
from backend.pipeline.model import Reply

# The levels of `output_config.effort` in the Messages API. Which of them a model accepts is
# decided by the API.
EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")
# A hard limit on thinking plus answer. Anthropic's effort guide asks for a large limit at high
# effort and above and names 64,000 tokens as a starting point. Without `claude_effort` the model
# runs at its own default, which is high for most models, so the same limit holds then.
MAX_TOKENS = 64000


def make_client(key: str) -> anthropic.Anthropic:
    """The SDK client. It waits and tries again by itself on HTTP 429 and on server errors."""
    return anthropic.Anthropic(api_key=key)


class ClaudeSender:
    """Sends one question to the Claude API and returns the text of the answer.

    `client` is the SDK client. Tests put a stand-in here that has `messages.stream`. `effort` is
    sent as `output_config.effort`. With None nothing is sent and the model's default applies.
    """

    def __init__(self, client: Any, name: str, effort: str | None = None) -> None:
        self._client = client
        self._name = name
        self._effort = effort

    def __call__(self, instructions: str, question: str) -> Reply:
        request: dict[str, Any] = {
            "model": self._name,
            "max_tokens": MAX_TOKENS,
            "system": instructions,
            "messages": [{"role": "user", "content": question}],
        }
        if self._effort is not None:
            request["output_config"] = {"effort": self._effort}
        try:
            # A request with a large `max_tokens` can run for minutes. Streaming keeps the
            # connection alive meanwhile, and the SDK refuses such a request without it.
            with self._client.messages.stream(**request) as stream:
                message = stream.get_final_message()
        except anthropic.APIStatusError as error:
            raise PipelineError(f"The Claude API answered with HTTP {error.status_code}.") from None
        except anthropic.APIConnectionError as error:
            raise PipelineError(f"The Claude API could not be reached ({type(error).__name__}).") from None
        except anthropic.APIError as error:
            raise PipelineError(f"The Claude API ended the answer with an error ({type(error).__name__}).") from None
        if message.stop_reason == "refusal":
            raise PipelineError("The Claude model refused to answer.")
        if message.stop_reason == "max_tokens":
            raise PipelineError(f"The answer of the Claude model was cut off at {MAX_TOKENS} tokens.")
        text = "".join(block.text for block in message.content if block.type == "text")
        return Reply(text=text, total_tokens=message.usage.input_tokens + message.usage.output_tokens)
