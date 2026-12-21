"""The connection to the Grok API. The key is never printed, logged or put into an error text."""

import http.client
import json
import time
import urllib.error
import urllib.request
from typing import Any

from backend.pipeline.errors import PipelineError
from backend.pipeline.model import Reply

API_URL = "https://api.x.ai/v1/chat/completions"
REQUEST_TIMEOUT_SECONDS = 180
# Waiting times after "too many requests" (HTTP 429) before the next try.
BACKOFF_SECONDS = (5, 20, 60)
# Measured on 18 December 2026: the same judgment took about 25 s with "low"
# and 60 to 140 s without it. A run has to finish within minutes.
REASONING_EFFORT = "low"
EFFORT_NOTE = f"{REASONING_EFFORT} (fixed in the pipeline)"


class GrokSender:
    """Sends one question to the Grok API and returns the text of the answer."""

    def __init__(self, key: str, name: str) -> None:
        self._key = key
        self._name = name

    def __call__(self, instructions: str, question: str) -> Reply:
        reply = self._post(
            {
                "model": self._name,
                "messages": [
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": question},
                ],
                "response_format": {"type": "json_object"},
                "reasoning_effort": REASONING_EFFORT,
            }
        )
        return Reply(text=reply_text(reply), total_tokens=(reply.get("usage") or {}).get("total_tokens"))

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
            except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as error:
                raise PipelineError(f"The Grok API could not be reached ({type(error).__name__}).") from None
        raise AssertionError("unreachable: the last try either returns or raises")


def reply_text(reply: Any) -> str:
    """The text the model wrote, taken out of the reply of the API."""
    try:
        text = reply["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        text = None
    if not isinstance(text, str):
        raise PipelineError("The Grok API answered without a text from the model.")
    return text
