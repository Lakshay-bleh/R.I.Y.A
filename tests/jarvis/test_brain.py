from types import SimpleNamespace as NS

import pytest

from riya.jarvis.brain import (
    ClaudeBrain,
    LocalBrain,
    ScriptedBrain,
    Step,
    ToolCall,
    build_brain,
    parse_json_object,
    tool_name,
    wire_name,
)
from riya.jarvis.settings import JarvisSettings
from riya.tools.definition import Tool


def tool(name="home.turn_on", schema=None):
    return Tool(
        name=name,
        description="does a thing",
        handler=lambda **kw: kw,
        input_schema=schema or {"type": "object", "properties": {"target": {"type": "string"}}, "required": ["target"]},
    )


class FakeMessages:
    def __init__(self, owner, responses):
        self.owner = owner
        self.responses = responses

    def create(self, **params):
        self.owner.requests.append(params)
        response = self.responses.pop(0)

        if isinstance(response, Exception):
            raise response

        return response


class FakeClient:
    def __init__(self, responses):
        self.requests = []
        self.messages = FakeMessages(self, responses)
        self.beta = NS(messages=FakeMessages(self, responses))


def reply(blocks, stop="end_turn"):
    return NS(content=blocks, stop_reason=stop)


def text(t):
    return NS(type="text", text=t)


def use(name, args, id="tu_1"):
    return NS(type="tool_use", name=name, input=args, id=id)


def test_tool_names_round_trip_through_claude_safe_names():
    assert wire_name("home.turn_on") == "home__turn_on"
    assert tool_name("home__turn_on") == "home.turn_on"


def test_claude_returns_text_answer():
    client = FakeClient([reply([text("Hello there")])])
    step = ClaudeBrain(client=client, fallbacks=False).think("sys", [{"role": "user", "content": "hi"}], [tool()])

    assert step.text == "Hello there"
    assert step.tool_calls == []
    assert step.stop == "end"


def test_claude_tool_call_is_parsed_and_unmapped():
    client = FakeClient([reply([text("on it"), use("home__turn_on", {"target": "lamp"})], "tool_use")])
    step = ClaudeBrain(client=client, fallbacks=False).think("sys", [], [tool()])

    assert step.stop == "tool_use"
    assert step.tool_calls == [ToolCall("tu_1", "home.turn_on", {"target": "lamp"})]
    # raw is kept untouched so thinking blocks survive being replayed
    assert len(step.raw) == 2


def test_claude_request_shape():
    client = FakeClient([reply([text("ok")])])
    ClaudeBrain(model="claude-sonnet-5-5", effort="high", client=client, fallbacks=False).think(
        "sys", [{"role": "user", "content": "hi"}], [tool()]
    )

    sent = client.requests[0]

    assert sent["model"] == "claude-sonnet-5-5"
    assert sent["system"] == "sys"
    assert sent["tools"][0]["name"] == "home__turn_on"
    assert sent["output_config"] == {"effort": "high"}
    assert sent["cache_control"] == {"type": "ephemeral"}
    assert "betas" not in sent


def test_fallbacks_use_beta_endpoint_with_default_mode():
    client = FakeClient([reply([text("ok")])])
    ClaudeBrain(client=client, fallbacks=True).think("sys", [], [])

    sent = client.requests[0]

    assert sent["fallbacks"] == "default"
    assert sent["betas"] == ["server-side-fallback-2026-07-01"]


def test_rejected_fallbacks_degrade_gracefully():
    class BadRequestError(Exception):
        pass

    client = FakeClient([BadRequestError("fallbacks not allowed"), reply([text("ok")])])
    # The retry goes through messages.create, so share one response queue.
    client.beta = NS(messages=client.messages)
    brain = ClaudeBrain(client=client, fallbacks=True)
    step = brain.think("sys", [], [])

    assert step.text == "ok"
    assert brain.fallbacks is False
    assert "fallbacks" in client.requests[0] and "fallbacks" not in client.requests[1]


def test_other_errors_propagate():
    client = FakeClient([RuntimeError("network down")])

    with pytest.raises(RuntimeError):
        ClaudeBrain(client=client, fallbacks=False).think("sys", [], [])


def test_refusal_is_reported_without_reading_content():
    client = FakeClient([NS(content=[], stop_reason="refusal")])
    step = ClaudeBrain(client=client, fallbacks=False).think("sys", [], [])

    assert step.stop == "refusal"
    assert "declined" in step.text


def test_truncated_tool_call_is_not_executed():
    client = FakeClient([reply([use("home__turn_on", {"target": "la"})], "max_tokens")])
    step = ClaudeBrain(client=client, fallbacks=False).think("sys", [], [tool()])

    assert step.stop == "truncated"
    assert step.tool_calls == []


# ---- local ----

def test_parse_json_object_tolerates_chatter():
    assert parse_json_object('Sure! {"tool": null, "final": "hi"} done') == {"tool": None, "final": "hi"}
    assert parse_json_object("no json here") is None


def test_local_brain_tool_call_and_final_answer():
    replies = iter([
        '{"tool": "home.turn_on", "arguments": {"target": "lamp"}}',
        '{"tool": null, "final": "The lamp is on."}',
        "just plain text",
        '{"tool": "made.up", "arguments": {}}',
    ])
    brain = LocalBrain(manager=None, generate=lambda messages, tools: next(replies))
    tools = [tool()]

    first = brain.think("sys", [{"role": "user", "content": "lamp on"}], tools)
    assert first.tool_calls[0].name == "home.turn_on"

    second = brain.think("sys", [], tools)
    assert second.text == "The lamp is on." and not second.tool_calls

    assert brain.think("sys", [], tools).text == "just plain text"
    # An invented tool is treated as plain text, never executed.
    assert not brain.think("sys", [], tools).tool_calls


def test_local_brain_flattens_tool_results_for_the_model():
    seen = {}

    def generate(messages, tools):
        seen["messages"] = messages
        return '{"tool": null, "final": "x"}'

    history = [
        {"role": "user", "content": "do it"},
        {"role": "assistant", "content": '{"tool": "a.b"}'},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "1", "content": "42"}]},
    ]
    LocalBrain(None, generate=generate).think("sys", history, [])

    assert seen["messages"][-1]["content"] == "Tool result: 42"
    assert "JSON" in seen["messages"][0]["content"]


# ---- selection ----

def test_auto_picks_claude_only_with_credentials(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)

    manager = NS(active_model=None)

    with pytest.raises(RuntimeError, match="No brain available"):
        build_brain(JarvisSettings(), manager_factory=lambda: manager)

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")

    assert build_brain(JarvisSettings()).name == "claude"


def test_local_brain_selected_when_model_loaded(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)

    brain = build_brain(JarvisSettings(), manager_factory=lambda: NS(active_model="m"))

    assert brain.name == "local"


def test_explicit_claude_without_key_explains(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)

    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        build_brain(JarvisSettings(brain="claude"))


def test_scripted_brain_builds_replayable_raw_blocks():
    brain = ScriptedBrain([Step(text="hi", tool_calls=[ToolCall("1", "a.b", {"x": 1})], stop="tool_use")])
    step = brain.think("s", [], [])

    assert step.raw[1] == {"type": "tool_use", "id": "1", "name": "a__b", "input": {"x": 1}}
