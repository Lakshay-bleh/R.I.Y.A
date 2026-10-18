import json
from types import SimpleNamespace as NS

import pytest

from riya.jarvis.brain import (
    ChatBrain, ScriptedBrain, Step, ToolCall, Vision, action_schema, build_stack,
    extract_text_tool_call, parse_json_object, resolve_tool_name, to_runtime_messages,
    tool_definitions, wire_name,
)
from riya.jarvis.models import Budget, LocalModel
from riya.jarvis.transports import Reply, ToolsUnsupported, TransportError
from riya.tools.definition import Tool


def tool(name="home.turn_on", schema=None):
    return Tool(
        name=name, description="does a thing", handler=lambda **kw: kw,
        input_schema=schema or {"type": "object", "properties": {"target": {"type": "string"}}, "required": ["target"]},
    )


TOOLS = [
    tool("home.turn_on"),
    tool("time.now", {"type": "object", "properties": {}}),
    Tool(name="audio.volume", description="volume", handler=lambda: None),  # no schema at all
]


class FakeTransport:
    """Returns queued Replies and records what it was asked."""

    def __init__(self, *replies, native=True):
        self.replies = list(replies)
        self.native_tools = native
        self.calls = []

    def chat(self, model, messages, **kwargs):
        self.calls.append({"messages": messages, **kwargs})
        reply = self.replies.pop(0)

        if isinstance(reply, Exception):
            raise reply

        return reply


def brain(*replies, kind="ollama", native=True, tools=True, vision=False, **kw):
    model = LocalModel("m", kind, "x", tools=tools, vision=vision)
    transport = FakeTransport(*replies, native=native)

    return ChatBrain(model, transport, **kw), transport


HISTORY = [
    {"role": "user", "content": "lamp on"},
    {"role": "assistant", "content": [
        {"type": "text", "text": "ok"},
        {"type": "tool_use", "id": "call_1", "name": "home.turn_on", "input": {"target": "lamp"}}]},
    {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "call_1", "content": '{"state": "on"}'}]},
]


# ---- names, definitions ----

def test_wire_names_are_plain_identifiers_and_resolve_back():
    assert wire_name("home.turn_on") == "home_turn_on"
    assert resolve_tool_name("home_turn_on", TOOLS) == "home.turn_on"
    assert resolve_tool_name("home.turn_on", TOOLS) == "home.turn_on"
    assert resolve_tool_name("home_turn_onn", TOOLS) == "home.turn_on"  # a typo is forgiven
    assert resolve_tool_name("rm_everything", TOOLS) == "rm_everything"  # an invention is not


def test_tool_definitions():
    defs = tool_definitions(TOOLS)

    assert defs[0]["name"] == "home_turn_on" and defs[0]["parameters"]["required"] == ["target"]
    assert defs[2]["parameters"] == {"type": "object", "properties": {}}  # schema-less tools still valid


# ---- history conversion ----

def test_ollama_native_history():
    out = to_runtime_messages(HISTORY, "ollama", native=True, images=False)

    assert out[1] == {"role": "assistant", "content": "ok", "tool_calls": [
        {"function": {"name": "home_turn_on", "arguments": {"target": "lamp"}}}]}
    assert out[2] == {"role": "tool", "content": '{"state": "on"}', "tool_name": "home_turn_on"}


def test_openai_native_history():
    out = to_runtime_messages(HISTORY, "openai", native=True, images=False)

    assert out[1]["tool_calls"][0] == {"id": "call_1", "type": "function", "function": {
        "name": "home_turn_on", "arguments": '{"target": "lamp"}'}}
    assert out[2] == {"role": "tool", "tool_call_id": "call_1", "content": '{"state": "on"}'}


def test_schema_mode_history_is_plain_turns():
    out = to_runtime_messages(HISTORY, "gguf", native=False, images=False)

    assert all(set(m) == {"role", "content"} for m in out)
    assert json.loads(out[1]["content"].splitlines()[-1]) == {"tool": "home.turn_on", "arguments": {"target": "lamp"}}
    assert out[2] == {"role": "user", "content": 'Tool result (home.turn_on): {"state": "on"}'}


SHOT = [
    {"role": "assistant", "content": [{"type": "tool_use", "id": "c", "name": "screen.capture", "input": {}}]},
    {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c", "content": [
        {"type": "text", "text": "{}"},
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}}]}]},
]


def test_screenshots_reach_vision_models_in_each_runtime_format():
    ollama = to_runtime_messages(SHOT, "ollama", native=True, images=True)
    openai = to_runtime_messages(SHOT, "openai", native=True, images=True)

    assert ollama[-1] == {"role": "user", "content": "Screenshot from the tool above.", "images": ["AAAA"]}
    assert openai[-1]["content"][1] == {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}
    assert ollama[-2]["role"] == "tool"  # the result itself stays a text tool message


def test_screenshots_are_dropped_for_text_only_models():
    out = to_runtime_messages(SHOT, "ollama", native=True, images=False)

    assert not any("images" in m for m in out) and out[-1]["role"] == "tool"


# ---- parsing ----

def test_text_tool_calls_are_recovered():
    assert extract_text_tool_call('<tool_call>\n{"name": "time_now", "arguments": {}}\n</tool_call>') == ("time_now", {})
    assert extract_text_tool_call('{"name": "a_b", "arguments": "{\\"x\\": 1}"}') == ("a_b", {"x": 1})
    assert extract_text_tool_call('{"tool": "a_b", "parameters": {"x": 2}}') == ("a_b", {"x": 2})
    assert extract_text_tool_call("It is three o'clock.") is None
    assert extract_text_tool_call('{"name": "a", "arguments": "not json"}') is None


def test_parse_json_object_tolerates_chatter_and_control_characters():
    assert parse_json_object('Sure! {"tool": null, "final": "hi"} done') == {"tool": None, "final": "hi"}
    assert parse_json_object('{"final": "a\x14b"}') == {"final": "a\x14b"}
    assert parse_json_object("no json") is None and parse_json_object("[1]") is None


# ---- native mode ----

def test_native_tool_call_is_parsed_and_names_resolved():
    b, transport = brain(Reply(text="", tool_calls=[{"name": "home_turn_on", "arguments": {"target": "lamp"}}]))
    step = b.think("sys", [{"role": "user", "content": "lamp on"}], TOOLS)

    assert step.stop == "tool_use"
    assert step.tool_calls == [ToolCall("call_1", "home.turn_on", {"target": "lamp"})]
    assert step.raw[0] == {"type": "tool_use", "id": "call_1", "name": "home.turn_on", "input": {"target": "lamp"}}
    sent = transport.calls[0]

    assert sent["tools"][0]["name"] == "home_turn_on" and sent["messages"][0] == {"role": "system", "content": "sys"}
    assert sent.get("schema") is None


def test_native_text_answer_and_thinking_is_stripped():
    b, _ = brain(Reply(text="<think>hmm, lamps</think>The lamp is on."))
    step = b.think("sys", [], TOOLS)

    assert step.text == "The lamp is on." and step.stop == "end"


def test_an_empty_reply_is_an_error_not_silence():
    b, _ = brain(Reply(text="<think>pondering forever</think>"))
    step = b.think("sys", [], TOOLS)

    assert step.stop == "truncated" and "empty reply" in step.text and step.raw is None


def test_tool_call_printed_as_text_still_works():
    b, _ = brain(Reply(text='<tool_call>{"name": "time_now", "arguments": {}}</tool_call>'))
    step = b.think("sys", [], TOOLS)

    assert [c.name for c in step.tool_calls] == ["time.now"]


def test_ids_stay_unique_across_turns():
    b, _ = brain(
        Reply(tool_calls=[{"name": "time_now", "arguments": {}}]),
        Reply(tool_calls=[{"name": "time_now", "arguments": {}}]),
    )

    assert b.think("s", [], TOOLS).tool_calls[0].id != b.think("s", [], TOOLS).tool_calls[0].id


def test_server_rejecting_tools_falls_back_to_schema_mode_and_remembers():
    answer = json.dumps({"thought": "t", "tool": "time.now", "arguments": {}})
    b, transport = brain(ToolsUnsupported("does not support tools"), Reply(text=answer),
                         Reply(text=json.dumps({"thought": "t", "tool": None, "final": "done"})))
    first = b.think("sys", [], TOOLS)

    assert first.tool_calls[0].name == "time.now"
    assert "tools" in transport.calls[0]  # the first attempt was native
    assert transport.calls[1]["schema"]["anyOf"]

    second = b.think("sys", [], TOOLS)

    assert second.text == "done"
    assert "tools" not in transport.calls[2]  # no second attempt at native mode


def test_models_known_to_lack_tools_use_schema_mode_directly():
    b, transport = brain(Reply(text=json.dumps({"thought": "t", "tool": None, "final": "hi"})), tools=False)

    assert b.think("sys", [], TOOLS).text == "hi" and "tools" not in transport.calls[0]


def test_tool_mode_override():
    b, _ = brain(tool_mode="schema")
    assert not b.native

    b, _ = brain(tool_mode="native", tools=False)
    assert b.native

    b, _ = brain(native=False)  # in-process GGUF has no native tools
    assert not b.native


# ---- schema mode ----

def test_schema_prompt_lists_tools_and_protocol():
    b, transport = brain(Reply(text=json.dumps({"thought": "t", "tool": None, "final": "x"})), native=False)
    b.think("You are RIYA.", [{"role": "user", "content": "hi"}], TOOLS)

    system = transport.calls[0]["messages"][0]["content"]

    assert system.startswith("You are RIYA.") and "ONE JSON object" in system
    assert "home.turn_on(target*: string)" in system


def test_schema_has_a_branch_per_tool_with_its_argument_schema_plus_final():
    schema = action_schema(TOOLS)
    branches = schema["anyOf"]

    assert len(branches) == len(TOOLS) + 1
    assert branches[0]["properties"]["tool"] == {"const": "home.turn_on"}
    assert branches[0]["properties"]["arguments"]["required"] == ["target"]
    assert branches[0]["properties"]["thought"]["maxLength"] == 200  # a rambling model must stop
    assert branches[-1]["properties"]["tool"] == {"type": "null"}

    simple = action_schema(TOOLS, detailed=False)

    assert simple["properties"]["tool"]["enum"] == ["home.turn_on", "time.now", "audio.volume", None]


def test_schema_mode_tool_call_and_final():
    b, _ = brain(
        Reply(text=json.dumps({"thought": "t", "tool": "home.turn_on", "arguments": {"target": "lamp"}})),
        Reply(text=json.dumps({"thought": "t", "tool": None, "final": "The lamp is on."})),
        native=False,
    )

    assert b.think("s", [], TOOLS).tool_calls[0].arguments == {"target": "lamp"}
    assert b.think("s", [], TOOLS).text == "The lamp is on."


def test_schema_mode_invented_tool_is_not_executed():
    b, _ = brain(Reply(text=json.dumps({"thought": "t", "tool": "rm_rf", "arguments": {}})), native=False)
    step = b.think("s", [], TOOLS)

    assert step.tool_calls == []


def test_schema_mode_never_shows_a_half_json_reply():
    b, _ = brain(Reply(text='{"thought": "I will think forev'), native=False)
    step = b.think("s", [], TOOLS)

    assert step.stop == "truncated" and not step.text.startswith("{")


def test_plain_text_reply_in_schema_mode_is_kept():
    b, _ = brain(Reply(text="Just chatting."), native=False)

    assert b.think("s", [], TOOLS).text == "Just chatting."


def test_complex_schema_rejected_by_a_runtime_retries_with_the_simple_one():
    ok = Reply(text=json.dumps({"thought": "t", "tool": "time.now", "arguments": {}}))
    b, transport = brain(TransportError("cannot compile grammar"), ok, native=False)
    step = b.think("s", [], TOOLS)

    assert step.tool_calls[0].name == "time.now"
    assert "anyOf" in transport.calls[0]["schema"] and "anyOf" not in transport.calls[1]["schema"]


def test_no_tools_means_plain_chat():
    b, transport = brain(Reply(text="Hello."), native=False)

    assert b.think("sys", [], []).text == "Hello." and transport.calls[0].get("schema") is None


# ---- properties ----

def test_vision_context_and_thinking_flags():
    b, transport = brain(Reply(text="x"), vision=True, num_ctx=4096, think=True)
    b.think("s", [], [])

    assert b.vision and b.context_chars == int(4096 * 3.0 * 0.55)
    assert transport.calls[0]["num_ctx"] == 4096 and transport.calls[0]["think"] is True


def test_vision_describer_uses_each_runtimes_image_format():
    for kind, check in (("ollama", lambda m: m["images"] == ["IMG"]),
                        ("openai", lambda m: m["content"][1]["image_url"]["url"].endswith("IMG"))):
        transport = FakeTransport(Reply(text="<think>x</think>A terminal window."))
        v = Vision(LocalModel("vl", kind, "x", vision=True), transport)

        assert v.describe("IMG", "what is open?") == "A terminal window."
        assert check(transport.calls[0]["messages"][0])

    assert "what is open?" in str(transport.calls[0]["messages"][0])


# ---- assembling ----

def settings(**kw):
    base = dict(model="auto", vision_model="auto", fast_model="auto", num_ctx=0, think=False,
                tool_mode="auto", max_tools=16)
    base.update(kw)

    return NS(**base)


def test_build_stack_without_models_explains_how_to_get_one():
    with pytest.raises(RuntimeError) as error:
        build_stack(settings(), models=[], budget=Budget(ram_mb=15000))

    assert "ollama pull qwen3:8b" in str(error.value) and "jarvis models" in str(error.value)


def test_build_stack_wires_roles_and_context():
    models = [
        LocalModel("qwen3:8b", "ollama", "http://x", params_b=8, size_mb=5200, tools=True, context=40960),
        LocalModel("qwen2.5vl:7b", "ollama", "http://x", params_b=7, size_mb=6000, tools=False, vision=True),
        LocalModel("qwen3:1.7b", "ollama", "http://x", params_b=1.7, size_mb=1400, tools=True),
    ]
    stack = build_stack(settings(), models=models, budget=Budget(ram_mb=15000, cores=4))

    assert stack.brain.name == "qwen3:8b" and stack.brain.num_ctx == 8192 and stack.brain.max_tools == 16
    assert stack.fast.name == "qwen3:1.7b"
    assert stack.vision.model.id == "qwen2.5vl:7b"  # the brain is text-only
    assert stack.roles.brain.id == "qwen3:8b"


def test_build_stack_uses_a_bigger_context_when_memory_allows():
    models = [LocalModel("qwen3:8b", "ollama", "x", params_b=8, size_mb=5200, tools=True, context=40960)]

    assert build_stack(settings(), models=models, budget=Budget(ram_mb=64000)).brain.num_ctx == 16384
    assert build_stack(settings(num_ctx=4096), models=models, budget=Budget(ram_mb=64000)).brain.num_ctx == 4096


def test_scripted_brain_builds_replayable_raw_blocks():
    b = ScriptedBrain([Step(text="hi", tool_calls=[ToolCall("1", "a.b", {"x": 1})], stop="tool_use")])
    step = b.think("s", [], [])

    assert step.raw[1] == {"type": "tool_use", "id": "1", "name": "a.b", "input": {"x": 1}}
