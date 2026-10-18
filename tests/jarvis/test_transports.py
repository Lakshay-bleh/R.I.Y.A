import pytest

from riya.jarvis.brain import ChatBrain, action_schema, parse_json_object
from riya.jarvis.models import LocalModel, discover_ollama
from riya.jarvis.transports import (
    GGUFTransport, OllamaTransport, OpenAITransport, ToolsUnsupported, TransportError,
    ollama_pull, strip_thinking, transport_for,
)
from riya.tools.definition import Tool
from tests.jarvis.fake_servers import FakeOllama, FakeOpenAI, ollama_message, openai_message


@pytest.fixture(autouse=True)
def loopback(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")


@pytest.fixture
def ollama():
    server = FakeOllama()
    yield server
    server.close()


@pytest.fixture
def openai():
    server = FakeOpenAI()
    yield server
    server.close()


MODEL = LocalModel("qwen3:8b", "ollama", "x", tools=True, thinking=True)
TOOL_DEFS = [{"name": "time_now", "description": "d", "parameters": {"type": "object", "properties": {}}}]


def test_strip_thinking():
    assert strip_thinking("<think>a\nb</think>Answer") == "Answer"
    assert strip_thinking("<think>never finished") == ""
    assert strip_thinking("  plain ") == "plain"


# ---- Ollama ----

def test_ollama_chat_request_shape(ollama):
    ollama.replies = [ollama_message("hi", thinking="hmm")]
    reply = OllamaTransport(ollama.url).chat(
        MODEL, [{"role": "user", "content": "x"}], tools=TOOL_DEFS, temperature=0.3,
        max_tokens=77, num_ctx=12000, think=True,
    )
    sent = ollama.requests[-1]["body"]

    assert (reply.text, reply.thinking) == ("hi", "hmm")
    assert sent["model"] == "qwen3:8b" and sent["stream"] is False and sent["think"] is True
    assert sent["options"] == {"temperature": 0.3, "num_ctx": 12000, "num_predict": 77}
    assert sent["tools"] == [{"type": "function", "function": TOOL_DEFS[0]}]
    assert sent["keep_alive"] == "30m"
    assert "format" not in sent


def test_ollama_passes_schema_as_format_and_only_sends_think_to_thinking_models(ollama):
    ollama.replies = [ollama_message("{}")]
    plain = LocalModel("llama3.2:3b", "ollama", "x", tools=True)
    OllamaTransport(ollama.url).chat(plain, [], schema={"type": "object"}, think=True)
    sent = ollama.requests[-1]["body"]

    assert sent["format"] == {"type": "object"} and "think" not in sent


def test_ollama_tool_calls_with_dict_or_string_arguments(ollama):
    ollama.replies = [ollama_message("", [("time_now", {"x": 1}), ("a", '{"y": 2}')])]
    reply = OllamaTransport(ollama.url).chat(MODEL, [], tools=TOOL_DEFS)

    assert reply.tool_calls == [{"name": "time_now", "arguments": {"x": 1}}, {"name": "a", "arguments": {"y": 2}}]


def test_ollama_model_without_tool_support_is_detected(ollama):
    ollama.replies = [(400, {"error": "registry.ollama.ai/library/gemma:2b does not support tools"})]

    with pytest.raises(ToolsUnsupported):
        OllamaTransport(ollama.url).chat(MODEL, [], tools=TOOL_DEFS)


def test_other_server_errors_and_dead_servers_are_readable(ollama):
    ollama.replies = [(500, {"error": "model failed to load, out of memory"})]

    with pytest.raises(TransportError, match="out of memory"):
        OllamaTransport(ollama.url).chat(MODEL, [])

    with pytest.raises(TransportError, match="Could not reach"):
        OllamaTransport("http://127.0.0.1:9").chat(MODEL, [])


def test_ollama_embeddings(ollama):
    ollama.embedding = [0.5, 0.5]

    assert OllamaTransport(ollama.url).embed(LocalModel("nomic", "ollama", "x"), ["a", "b"]) == [[0.5, 0.5]] * 2


def test_ollama_pull_streams_progress(ollama):
    events = []
    ollama_pull(ollama.url, "qwen3:8b", lambda status, done, total: events.append((status, done, total)))

    assert events[0] == ("pulling manifest", None, None) and events[-1][0] == "success"
    assert ("downloading", 50, 100) in events
    assert ollama.requests[-1]["body"] == {"name": "qwen3:8b", "stream": True}


# ---- OpenAI-compatible ----

def test_openai_chat_request_and_tool_call_parsing(openai):
    openai.replies = [openai_message("", [("time_now", {"tz": "UTC"})])]
    model = LocalModel("local-model", "openai", openai.url)
    reply = OpenAITransport(openai.url).chat(model, [{"role": "user", "content": "x"}], tools=TOOL_DEFS, max_tokens=50)
    sent = openai.requests[-1]["body"]

    assert reply.tool_calls == [{"name": "time_now", "arguments": {"tz": "UTC"}}]
    assert sent["model"] == "local-model" and sent["max_tokens"] == 50 and sent["tools"][0]["type"] == "function"
    assert openai.requests[-1]["path"] == "/v1/chat/completions"


def test_openai_schema_uses_json_schema_then_falls_back_to_json_object(openai):
    openai.replies = [(400, {"error": "unsupported response_format"}), openai_message('{"a": 1}')]
    model = LocalModel("m", "openai", openai.url)
    reply = OpenAITransport(openai.url).chat(model, [], schema={"type": "object"})
    first, second = [r["body"]["response_format"] for r in openai.requests]

    assert first["type"] == "json_schema" and first["json_schema"]["schema"] == {"type": "object"}
    assert second == {"type": "json_object", "schema": {"type": "object"}}
    assert reply.text == '{"a": 1}'


def test_openai_malformed_tool_arguments_become_empty(openai):
    openai.replies = [{"choices": [{"message": {"content": None, "tool_calls": [
        {"function": {"name": "a", "arguments": "{broken"}}]}}]}]
    reply = OpenAITransport(openai.url).chat(LocalModel("m", "openai", openai.url), [], tools=TOOL_DEFS)

    assert reply.tool_calls == [{"name": "a", "arguments": {}}] and reply.text == ""


def test_openai_embeddings(openai):
    assert OpenAITransport(openai.url).embed(LocalModel("e", "openai", openai.url), ["a"]) == [[1.0, 0.0]]


def test_transport_selection():
    assert isinstance(transport_for(LocalModel("a", "ollama", "http://x:1")), OllamaTransport)
    assert isinstance(transport_for(LocalModel("a", "openai", "http://x:2")), OpenAITransport)
    assert isinstance(transport_for(LocalModel("a", "gguf", "/f.gguf")), GGUFTransport)


# ---- a whole agent turn over real HTTP ----

def test_chat_brain_over_ollama_http_end_to_end(ollama):
    ollama.models = [{"name": "qwen3:8b", "size": 5.2e9, "params": "8B"}]
    ollama.show = {"qwen3:8b": {"capabilities": ["completion", "tools"]}}
    found = discover_ollama(ollama.url)[0]
    ollama.replies = [
        ollama_message("", [("time_now", {})]),
        ollama_message("It is Saturday."),
    ]

    from riya.ai.tool_service import ToolService
    from riya.jarvis.agent import Agent
    from riya.tools.api import ToolAPI
    from riya.tools.builtin.helpers import make_tool
    from riya.tools.registry import ToolRegistry
    from riya.tools.safety import SafetyPolicy

    registry = ToolRegistry()
    registry.register(make_tool("time.now", "Current time.", lambda: {"weekday": "Saturday"}, risk="safe"))
    agent = Agent(ChatBrain(found, num_ctx=4096), ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy())))
    result = agent.run("what day is it?")

    assert result.answer == "It is Saturday." and result.stopped == "done"

    first, second = [r["body"] for r in ollama.requests if r["path"] == "/api/chat"]

    assert first["tools"][0]["function"]["name"] == "time_now"
    assert second["messages"][-2]["tool_calls"][0]["function"]["name"] == "time_now"
    assert second["messages"][-1] == {"role": "tool", "content": '{"weekday": "Saturday"}', "tool_name": "time_now"}


# ---- real llama.cpp, in-process ----

@pytest.fixture(scope="module")
def toy_gguf(tmp_path_factory):
    pytest.importorskip("gguf")
    pytest.importorskip("llama_cpp")
    from tests.jarvis.toy_gguf import write_toy_gguf

    path = tmp_path_factory.mktemp("toy") / "toy-1b-instruct-Q8_0.gguf"

    return write_toy_gguf(path)


def tools_for_schema():
    schema = {"type": "object", "properties": {
        "target": {"type": "string"}, "level": {"type": "integer"}, "mode": {"enum": ["a", "b"]}},
        "required": ["target", "level", "mode"]}

    return [Tool(name="x.set", description="d", handler=lambda **k: k, input_schema=schema),
            Tool(name="time.now", description="d", handler=lambda: None, input_schema={"type": "object", "properties": {}})]


def test_real_gguf_loads_and_is_discovered(toy_gguf):
    from riya.jarvis.models import scan_gguf

    found = scan_gguf([toy_gguf.parent])

    assert [m.id for m in found] == ["toy-1b-instruct-Q8_0"] and found[0].params_b == 1.0 and found[0].quant == "Q8_0"

    reply = GGUFTransport().chat(found[0], [{"role": "user", "content": "hi"}], max_tokens=4, num_ctx=512)

    assert isinstance(reply.text, str)


def test_real_grammar_decoding_forces_valid_tool_calls_even_from_random_weights(toy_gguf):
    jsonschema = pytest.importorskip("jsonschema")
    from riya.jarvis.models import scan_gguf

    model = scan_gguf([toy_gguf.parent])[0]
    tools = tools_for_schema()
    only_tools = {"anyOf": action_schema(tools)["anyOf"][:-1]}  # no 'final' escape hatch
    transport = GGUFTransport()
    chosen = set()

    for i in range(10):
        reply = transport.chat(model, [{"role": "user", "content": f"go {i}"}], schema=only_tools,
                               temperature=1.0, max_tokens=600, num_ctx=1024)
        data = parse_json_object(reply.text)
        tool = next(t for t in tools if t.name == data["tool"])
        jsonschema.validate(data["arguments"], tool.input_schema)
        chosen.add(data["tool"])

    assert chosen  # every single call was well-formed and schema-valid


def test_real_chat_brain_never_leaks_raw_json(toy_gguf):
    from riya.jarvis.models import scan_gguf

    model = scan_gguf([toy_gguf.parent])[0]
    brain = ChatBrain(model, GGUFTransport(), num_ctx=1024, max_tokens=700)

    for i in range(4):
        step = brain.think("You are RIYA.", [{"role": "user", "content": f"hello {i}"}], tools_for_schema())

        assert step.stop in ("end", "tool_use", "truncated") and not step.text.lstrip().startswith("{")
        assert all(c.name in ("x.set", "time.now") for c in step.tool_calls)
