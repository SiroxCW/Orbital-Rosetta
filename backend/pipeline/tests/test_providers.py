"""The model provider: config.json, the one `ask` for both providers, and the Claude connection.

Nothing here uses the network. Claude is reached through a stand-in for the SDK client.
"""

import json
import shutil
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx2
import pytest

from backend.pipeline import grok, providers
from backend.pipeline.claude import EFFORT, MAX_TOKENS, ClaudeSender
from backend.pipeline.errors import PipelineError
from backend.pipeline.grok import GrokSender
from backend.pipeline.model import MAX_REQUESTS_PER_RUN, ProviderModel, Reply, json_object
from backend.pipeline.providers import model_from_config, read_settings
from backend.pipeline.run import MODEL_INSTRUCTIONS, run
from backend.pipeline.tests.helpers import EXAMPLE_NORAD, EXAMPLES

REQUEST = httpx2.Request("POST", "https://claude.invalid/v1/messages")
ACCESS_OK = '{"access": "ok"}'
SAYS_READY = '{"verdict": "ready", "cause": "none", "reason": "Structured."}'


def write_config(folder: Path, entries: dict[str, Any]) -> Path:
    path = folder / "config.json"
    path.write_text(json.dumps(entries), encoding="utf-8")
    return path


def claude_message(text: str, stop_reason: str = "end_turn") -> SimpleNamespace:
    """What `messages.create` of the SDK returns, as far as the pipeline reads it."""
    return SimpleNamespace(
        content=[SimpleNamespace(type="thinking", thinking="..."), SimpleNamespace(type="text", text=text)],
        stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=120, output_tokens=30),
    )


class FakeClaudeClient:
    """Stands in for `anthropic.Anthropic`. Gives the prepared results in order and remembers the requests."""

    def __init__(self, results: list[Any]) -> None:
        self.results = list(results)
        self.requests: list[dict[str, Any]] = []
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **request: Any) -> SimpleNamespace:
        self.requests.append(request)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def claude_model(client: FakeClaudeClient) -> ProviderModel:
    return ProviderModel("claude", "claude-test-model", ClaudeSender(client, "claude-test-model"))


# --- config.json -------------------------------------------------------------


def test_without_a_provider_entry_grok_is_used(tmp_path: Path) -> None:
    settings = read_settings(write_config(tmp_path, {"grok": "grok-key", "grok_model": "grok-test-model"}))
    assert (settings.provider, settings.key, settings.model_name) == ("grok", "grok-key", "grok-test-model")


def test_provider_claude_uses_the_claude_entries(tmp_path: Path) -> None:
    entries = {"provider": "claude", "grok": "grok-key", "grok_model": "g", "claude": "claude-key", "claude_model": "c"}
    settings = read_settings(write_config(tmp_path, entries))
    assert (settings.provider, settings.key, settings.model_name) == ("claude", "claude-key", "c")


@pytest.mark.parametrize(
    ("entries", "expected"),
    [
        ({"grok": "secret-key-value"}, "config.json needs the keys grok and grok_model, because the provider is grok."),
        (
            {"provider": "claude", "grok": "secret-key-value", "grok_model": "g"},
            "config.json needs the keys claude and claude_model, because the provider is claude.",
        ),
        (
            {"provider": "claude", "claude": "  ", "claude_model": "c"},
            "config.json needs the keys claude and claude_model, because the provider is claude.",
        ),
        ({"provider": "gpt", "grok": "secret-key-value"}, 'config.json: "provider" must be "grok" or "claude".'),
    ],
)
def test_missing_key_of_the_chosen_provider_fails_with_one_clear_line(
    tmp_path: Path, entries: dict[str, str], expected: str
) -> None:
    with pytest.raises(PipelineError) as error:
        read_settings(write_config(tmp_path, entries))
    assert str(error.value) == expected
    assert "secret-key-value" not in str(error.value)


def test_missing_config_fails_with_one_clear_line(tmp_path: Path) -> None:
    with pytest.raises(PipelineError, match="config.json does not exist"):
        read_settings(tmp_path / "config.json")


def test_run_with_a_missing_claude_key_ends_in_failed_with_one_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    shutil.copytree(EXAMPLES / "data", tmp_path / "data")
    monkeypatch.setenv("ROSETTA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ROSETTA_RESULTS_DIR", str(tmp_path / "results"))
    config = write_config(tmp_path, {"provider": "claude", "grok": "grok-key", "grok_model": "g"})
    code = run(EXAMPLE_NORAD, check_only=True, make_model=lambda: model_from_config(config))
    status = json.loads((tmp_path / "results" / str(EXAMPLE_NORAD) / "status.json").read_text(encoding="utf-8"))
    assert code == 1
    assert status["state"] == "failed"
    assert "needs the keys claude and claude_model" in status["message"]
    assert capsys.readouterr().err.count("\n") == 1


def test_model_from_config_builds_the_chosen_provider_without_a_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made: list[str] = []
    monkeypatch.setattr(providers, "make_client", lambda key: made.append(key) or FakeClaudeClient([]))
    claude = model_from_config(
        write_config(tmp_path, {"provider": "claude", "claude": "claude-key", "claude_model": "claude-test-model"})
    )
    assert (claude.provider, claude.name, made) == ("claude", "claude-test-model", ["claude-key"])
    grok_model = model_from_config(write_config(tmp_path, {"grok": "grok-key", "grok_model": "grok-test-model"}))
    assert (grok_model.provider, grok_model.name, made) == ("grok", "grok-test-model", ["claude-key"])


# --- the one ask for both providers ------------------------------------------


def test_text_of_a_model_becomes_a_json_object() -> None:
    assert json_object(ACCESS_OK) == {"access": "ok"}
    assert json_object('```json\n{"access": "ok"}\n```') == {"access": "ok"}
    assert json_object('Here it is: {"a": {"b": 1}} Done.') == {"a": {"b": 1}}
    for text in ("sure, here it is", "[1, 2]", "", '{"cut": '):
        with pytest.raises(PipelineError):
            json_object(text)


def test_both_providers_get_the_same_instructions_and_question(monkeypatch: pytest.MonkeyPatch) -> None:
    client = FakeClaudeClient([claude_message(ACCESS_OK)])
    posted: list[dict[str, Any]] = []
    sender = GrokSender("grok-key", "grok-test-model")
    monkeypatch.setattr(
        sender, "_post", lambda body: posted.append(body) or {"choices": [{"message": {"content": ACCESS_OK}}]}
    )
    for model in (claude_model(client), ProviderModel("grok", "grok-test-model", sender)):
        assert model.ask("the instructions", "the question").data == {"access": "ok"}
    (to_claude,), (to_grok,) = client.requests, posted
    assert to_claude["system"] == to_grok["messages"][0]["content"] == "the instructions"
    assert to_claude["messages"] == [to_grok["messages"][1]] == [{"role": "user", "content": "the question"}]


def test_request_limit_holds_for_every_provider() -> None:
    model = ProviderModel("claude", "claude-test-model", lambda instructions, question: Reply(ACCESS_OK, None))
    for _ in range(MAX_REQUESTS_PER_RUN):
        model.ask("instructions", "question")
    with pytest.raises(PipelineError, match="limit of 40 model requests"):
        model.ask("instructions", "question")


def test_grok_reply_without_a_text_is_an_error() -> None:
    assert grok.reply_text({"choices": [{"message": {"content": ACCESS_OK}}]}) == ACCESS_OK
    for reply in ({}, {"choices": []}, {"choices": [{"message": {"content": None}}]}):
        with pytest.raises(PipelineError):
            grok.reply_text(reply)


# --- Claude ------------------------------------------------------------------


def test_claude_request_has_the_form_of_the_sdk_and_the_answer_is_read_from_the_text_blocks() -> None:
    client = FakeClaudeClient([claude_message(ACCESS_OK)])
    answer = claude_model(client).ask("the instructions", "the question")
    assert client.requests == [
        {
            "model": "claude-test-model",
            "max_tokens": MAX_TOKENS,
            "system": "the instructions",
            "messages": [{"role": "user", "content": "the question"}],
            "output_config": {"effort": EFFORT},
        }
    ]
    assert answer.data == {"access": "ok"}
    assert answer.total_tokens == 150


def test_claude_errors_become_one_line_without_the_text_of_the_sdk() -> None:
    denied = anthropic.APIStatusError(
        "the key secret-key-value is wrong", response=httpx2.Response(401, request=REQUEST), body=None
    )
    unreachable = anthropic.APIConnectionError(message="no route with secret-key-value", request=REQUEST)
    for error, expected in (
        (denied, "The Claude API answered with HTTP 401."),
        (unreachable, "The Claude API could not be reached (APIConnectionError)."),
        (anthropic.APITimeoutError(request=REQUEST), "The Claude API could not be reached (APITimeoutError)."),
    ):
        with pytest.raises(PipelineError) as raised:
            claude_model(FakeClaudeClient([error])).ask("instructions", "question")
        assert str(raised.value) == expected


def test_claude_answer_that_was_refused_or_cut_off_is_an_error() -> None:
    for stop_reason, expected in (("refusal", "refused to answer"), ("max_tokens", "was cut off")):
        with pytest.raises(PipelineError, match=expected):
            claude_model(FakeClaudeClient([claude_message("", stop_reason)])).ask("instructions", "question")


# --- log.md and report.md ----------------------------------------------------


def test_log_and_report_of_a_run_name_the_provider_and_the_model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shutil.copytree(EXAMPLES / "data", tmp_path / "data")
    monkeypatch.setenv("ROSETTA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ROSETTA_RESULTS_DIR", str(tmp_path / "results"))
    client = FakeClaudeClient([claude_message(ACCESS_OK), claude_message(SAYS_READY)])
    code = run(EXAMPLE_NORAD, check_only=False, make_model=lambda: claude_model(client), min_messages=5)
    results = tmp_path / "results" / str(EXAMPLE_NORAD)
    assert code == 0
    assert all(request["system"] == MODEL_INSTRUCTIONS for request in client.requests)
    for name in ("log.md", "report.md"):
        assert "Model provider: claude. Model: claude-test-model." in (results / name).read_text(encoding="utf-8")
