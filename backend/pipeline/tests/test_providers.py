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
from backend.pipeline.claude import MAX_TOKENS, ClaudeSender
from backend.pipeline.errors import PipelineError
from backend.pipeline.grok import GrokSender
from backend.pipeline.model import MAX_REQUESTS_PER_RUN, ProviderModel, Reply, json_object, model_note
from backend.pipeline.providers import model_from_config, read_settings
from backend.pipeline.run import MODEL_INSTRUCTIONS, run
from backend.pipeline.tests.helpers import EXAMPLE_NORAD, EXAMPLES

REQUEST = httpx2.Request("POST", "https://claude.invalid/v1/messages")
ACCESS_OK = '{"access": "ok"}'
OK_REPLY = Reply(ACCESS_OK, None)
SAYS_READY = '{"verdict": "ready", "cause": "none", "reason": "Structured."}'


def write_config(folder: Path, entries: dict[str, Any]) -> Path:
    path = folder / "config.json"
    path.write_text(json.dumps(entries), encoding="utf-8")
    return path


def claude_message(text: str, stop_reason: str = "end_turn") -> SimpleNamespace:
    """The final message of a stream of the SDK, as far as the pipeline reads it."""
    return SimpleNamespace(
        content=[SimpleNamespace(type="thinking", thinking="..."), SimpleNamespace(type="text", text=text)],
        stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=120, output_tokens=30),
    )


class FakeStream:
    """Stands in for the stream of the SDK: a `with` block that gives the final message, or raises."""

    def __init__(self, result: Any) -> None:
        self.result = result

    def __enter__(self) -> "FakeStream":
        if isinstance(self.result, Exception):
            raise self.result
        return self

    def __exit__(self, *error: object) -> None:
        return None

    def get_final_message(self) -> SimpleNamespace:
        return self.result


class FakeClaudeClient:
    """Stands in for `anthropic.Anthropic`. Gives the prepared results in order and remembers the requests."""

    def __init__(self, results: list[Any]) -> None:
        self.results = list(results)
        self.requests: list[dict[str, Any]] = []
        self.messages = SimpleNamespace(stream=self.stream)

    def stream(self, **request: Any) -> FakeStream:
        self.requests.append(request)
        return FakeStream(self.results.pop(0))


def claude_model(client: FakeClaudeClient, effort: str | None = None) -> ProviderModel:
    send = ClaudeSender(client, "claude-test-model", effort)
    return ProviderModel("claude", "claude-test-model", effort or providers.NO_CLAUDE_EFFORT, send)


# --- config.json -------------------------------------------------------------


def test_without_a_provider_entry_grok_is_used(tmp_path: Path) -> None:
    settings = read_settings(write_config(tmp_path, {"grok": "grok-key", "grok_model": "grok-test-model"}))
    assert (settings.provider, settings.key, settings.model_name) == ("grok", "grok-key", "grok-test-model")
    assert "grok-key" not in repr(settings)


def test_llm_validation_rejects_unhashable_bool_and_empty_lists() -> None:
    from backend.pipeline.findings import Finding, Reading, checked_judgments, reading_problem
    from backend.pipeline.message_types import checked_markers

    assert reading_problem({"role": ["bad"]}, {"counter"}) is not None
    assert reading_problem({"role": {"bad": 1}}, {"counter"}) is not None

    fake_group = SimpleNamespace(length=10, marker_candidates={0: {1: 5}})
    assert checked_markers({"groups": []}, [fake_group]) is None
    assert checked_markers({"groups": [{"length": [10], "marker_offsets": [0], "reason": "x"}]}, [fake_group]) is None
    assert checked_markers({"groups": [{"length": 10, "marker_offsets": [False], "reason": "x"}]}, [fake_group]) is None

    fake_finding = Finding(
        test="clock",
        message_type=SimpleNamespace(label="A"),
        readings=[Reading("counter", SimpleNamespace(), "ev")],
        measured={},
        strength=1.0,
        independent="yes",
    )
    judgments, problems = checked_judgments({"findings": []}, [fake_finding])
    assert judgments == {}
    assert problems == ['the list "findings" is empty']

    from backend.pipeline.findings import formula_factor
    from backend.pipeline.ksy import TypeLayout, type_lines
    from backend.pipeline.physics import DecodedColumn

    # Infinite or underflowed-to-zero formula factors must be rejected.
    assert formula_factor("raw * " + "9" * 400) is None
    assert formula_factor("raw / " + "9" * 400) is None

    # Kaitai helper instance names must never collide with a column ending in _raw.
    layout = TypeLayout(
        label="len10",
        length=10,
        markers=[],
        checksum_seen=False,
        columns=[
            DecodedColumn("len10_offset_0", "len10", 0, "u16 LE", 0.5),
            DecodedColumn("len10_offset_0_raw", "len10", 2, "u16 LE", 1.0),
        ],
    )
    rendered = "\n".join(type_lines(layout, {"len10_offset_0": "d1", "len10_offset_0_raw": "d2"}))
    assert rendered.count("      len10_offset_0_raw:") == 1
    assert "      len10_offset_0_raw_:" in rendered


def test_provider_claude_uses_the_claude_entries(tmp_path: Path) -> None:
    entries = {"provider": "claude", "grok": "grok-key", "grok_model": "g", "claude": "claude-key", "claude_model": "c"}
    settings = read_settings(write_config(tmp_path, entries))
    assert (settings.provider, settings.key, settings.model_name) == ("claude", "claude-key", "c")
    assert settings.claude_effort is None


def test_claude_effort_is_read_when_it_is_set(tmp_path: Path) -> None:
    entries = {"provider": "claude", "claude": "claude-key", "claude_model": "c", "claude_effort": "xhigh"}
    assert read_settings(write_config(tmp_path, entries)).claude_effort == "xhigh"


@pytest.mark.parametrize("effort", ["very high", "", 3, "adaptive"])
def test_claude_effort_that_is_no_effort_level_fails_with_one_clear_line(tmp_path: Path, effort: Any) -> None:
    entries = {"provider": "claude", "claude": "claude-key", "claude_model": "c", "claude_effort": effort}
    with pytest.raises(PipelineError) as error:
        read_settings(write_config(tmp_path, entries))
    assert str(error.value) == (
        'config.json: "claude_effort" must be one of low, medium, high, xhigh, max, or be left out.'
    )


def test_claude_effort_is_not_looked_at_when_the_provider_is_grok(tmp_path: Path) -> None:
    entries = {"grok": "grok-key", "grok_model": "g", "claude_effort": "very high"}
    assert read_settings(write_config(tmp_path, entries)).claude_effort is None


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
    assert model_note(claude) == (
        "Model provider: claude. Model: claude-test-model. Effort: not set (the model's default applies)."
    )
    assert model_note(grok_model) == "Model provider: grok. Model: grok-test-model. Effort: low (fixed in the pipeline)."


def test_claude_effort_from_config_reaches_the_request_and_the_note(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = FakeClaudeClient([claude_message(ACCESS_OK)])
    monkeypatch.setattr(providers, "make_client", lambda key: client)
    entries = {"provider": "claude", "claude": "claude-key", "claude_model": "claude-test-model", "claude_effort": "xhigh"}
    model = model_from_config(write_config(tmp_path, entries))
    model.ask("the instructions", "the question")
    assert client.requests[0]["output_config"] == {"effort": "xhigh"}
    assert model_note(model) == "Model provider: claude. Model: claude-test-model. Effort: xhigh."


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
    for model in (claude_model(client), ProviderModel("grok", "grok-test-model", "test-effort", sender)):
        assert model.ask("the instructions", "the question").data == {"access": "ok"}
    (to_claude,), (to_grok,) = client.requests, posted
    assert to_claude["system"] == to_grok["messages"][0]["content"] == "the instructions"
    assert to_claude["messages"] == [to_grok["messages"][1]] == [{"role": "user", "content": "the question"}]


def test_request_limit_holds_for_every_provider() -> None:
    model = ProviderModel("claude", "claude-test-model", "test-effort", lambda instructions, question: OK_REPLY)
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


def test_without_an_effort_the_claude_request_holds_no_output_config() -> None:
    client = FakeClaudeClient([claude_message(ACCESS_OK)])
    answer = claude_model(client).ask("the instructions", "the question")
    assert client.requests == [
        {
            "model": "claude-test-model",
            "max_tokens": MAX_TOKENS,
            "system": "the instructions",
            "messages": [{"role": "user", "content": "the question"}],
        }
    ]
    assert answer.data == {"access": "ok"}
    assert answer.total_tokens == 150


def test_with_an_effort_the_claude_request_sends_it_as_output_config() -> None:
    client = FakeClaudeClient([claude_message(ACCESS_OK)])
    claude_model(client, effort="xhigh").ask("the instructions", "the question")
    (request,) = client.requests
    assert request["output_config"] == {"effort": "xhigh"}
    assert set(request) == {"model", "max_tokens", "system", "messages", "output_config"}


def test_claude_request_leaves_room_for_thinking_at_high_effort() -> None:
    # Thinking counts towards max_tokens. Anthropic's effort guide names 64,000 as a starting point.
    assert MAX_TOKENS >= 64000


def test_claude_errors_become_one_line_without_the_text_of_the_sdk() -> None:
    denied = anthropic.APIStatusError(
        "the key secret-key-value is wrong", response=httpx2.Response(401, request=REQUEST), body=None
    )
    unreachable = anthropic.APIConnectionError(message="no route with secret-key-value", request=REQUEST)
    for error, expected in (
        (denied, "The Claude API answered with HTTP 401."),
        (unreachable, "The Claude API could not be reached (APIConnectionError)."),
        (anthropic.APITimeoutError(request=REQUEST), "The Claude API could not be reached (APITimeoutError)."),
        (
            anthropic.APIError("the stream broke with secret-key-value", REQUEST, body=None),
            "The Claude API ended the answer with an error (APIError).",
        ),
    ):
        with pytest.raises(PipelineError) as raised:
            claude_model(FakeClaudeClient([error])).ask("instructions", "question")
        assert str(raised.value) == expected


def test_claude_answer_that_was_refused_or_cut_off_is_an_error() -> None:
    for stop_reason, expected in (("refusal", "refused to answer"), ("max_tokens", "was cut off")):
        with pytest.raises(PipelineError, match=expected):
            claude_model(FakeClaudeClient([claude_message("", stop_reason)])).ask("instructions", "question")


def sse(name: str, data: dict[str, Any]) -> str:
    return f"event: {name}\ndata: {json.dumps({'type': name, **data})}\n\n"


ANSWER_STREAM = "".join(
    [
        sse(
            "message_start",
            {
                "message": {
                    "id": "msg_test",
                    "type": "message",
                    "role": "assistant",
                    "model": "claude-test-model",
                    "content": [],
                    "stop_reason": None,
                    "stop_sequence": None,
                    "usage": {"input_tokens": 120, "output_tokens": 1},
                }
            },
        ),
        sse("content_block_start", {"index": 0, "content_block": {"type": "text", "text": ""}}),
        sse("ping", {}),
        sse("content_block_delta", {"index": 0, "delta": {"type": "text_delta", "text": '{"access": '}}),
        sse("content_block_delta", {"index": 0, "delta": {"type": "text_delta", "text": '"ok"}'}}),
        sse("content_block_stop", {"index": 0}),
        sse("message_delta", {"delta": {"stop_reason": "end_turn", "stop_sequence": None}, "usage": {"output_tokens": 30}}),
        sse("message_stop", {}),
    ]
)


def test_real_sdk_client_streams_the_request_and_sends_the_effort_only_when_set() -> None:
    # The SDK itself, with a transport that answers in this process instead of the network.
    bodies: list[dict[str, Any]] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        bodies.append(json.loads(request.content))
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=ANSWER_STREAM.encode())

    client = anthropic.Anthropic(api_key="test-key", http_client=httpx2.Client(transport=httpx2.MockTransport(answer)))
    for effort in (None, "xhigh"):
        reply = ClaudeSender(client, "claude-test-model", effort)("the instructions", "the question")
        assert reply == Reply(ACCESS_OK, 150)
    without, with_effort = bodies
    assert without["stream"] is True and without["max_tokens"] == MAX_TOKENS
    assert "output_config" not in without
    assert with_effort["output_config"] == {"effort": "xhigh"}


# --- log.md and report.md ----------------------------------------------------


def test_log_and_report_of_a_run_name_the_provider_the_model_and_the_effort(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shutil.copytree(EXAMPLES / "data", tmp_path / "data")
    monkeypatch.setenv("ROSETTA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ROSETTA_RESULTS_DIR", str(tmp_path / "results"))
    client = FakeClaudeClient([claude_message(ACCESS_OK), claude_message(SAYS_READY)])
    code = run(EXAMPLE_NORAD, check_only=False, make_model=lambda: claude_model(client, "xhigh"), min_messages=5)
    results = tmp_path / "results" / str(EXAMPLE_NORAD)
    assert code == 0
    assert all(request["system"] == MODEL_INSTRUCTIONS for request in client.requests)
    assert all(request["output_config"] == {"effort": "xhigh"} for request in client.requests)
    for name in ("log.md", "report.md"):
        text = (results / name).read_text(encoding="utf-8")
        assert "Model provider: claude. Model: claude-test-model. Effort: xhigh." in text
