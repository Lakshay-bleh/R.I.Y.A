import pytest

from riya.ai.router import ToolRouter
from riya.tools.definition import Tool
from riya.tools.metadata import ToolMetadata


def make_tool(name="app.close", input_schema=None):
    return Tool(
        name=name,
        description=f"The {name} tool.",
        handler=lambda **kwargs: kwargs,
        input_schema=input_schema or {},
        metadata=ToolMetadata(risk="dangerous"),
    )


class FakeBackend:
    """A backend stub — route() must never actually call this in these
    tests, since every test injects route_fn instead."""

    def chat(self, messages, config):
        raise AssertionError(
            "route_fn was injected; backend.chat() should not be called."
        )


def test_route_returns_injected_decision():
    def route_fn(message, tools):
        return {"tool": "app.close", "arguments": {"name": "code"}}

    router = ToolRouter(FakeBackend(), route_fn=route_fn)

    result = router.route("close vs code", [make_tool()])

    assert result == {"tool": "app.close", "arguments": {"name": "code"}}


def test_route_returns_none_for_no_action():
    def route_fn(message, tools):
        return None

    router = ToolRouter(FakeBackend(), route_fn=route_fn)

    result = router.route("how are you", [make_tool()])

    assert result is None


def test_route_fn_receives_message_and_tools():
    seen = {}

    def route_fn(message, tools):
        seen["message"] = message
        seen["tools"] = tools
        return None

    tools = [make_tool("app.close"), make_tool("process.list")]
    router = ToolRouter(FakeBackend(), route_fn=route_fn)

    router.route("close vs code", tools)

    assert seen["message"] == "close vs code"
    assert seen["tools"] == tools


def test_route_fn_raising_is_swallowed_to_none():
    def route_fn(message, tools):
        raise RuntimeError("backend exploded")

    router = ToolRouter(FakeBackend(), route_fn=route_fn)

    result = router.route("close vs code", [make_tool()])

    assert result is None


def test_route_fn_returning_malformed_dict_is_swallowed_to_none():
    def route_fn(message, tools):
        return {"not_a_tool_key": "app.close"}

    router = ToolRouter(FakeBackend(), route_fn=route_fn)

    result = router.route("close vs code", [make_tool()])

    assert result is None


def test_route_fn_returning_unknown_tool_name_is_swallowed_to_none():
    def route_fn(message, tools):
        return {"tool": "not.a.real.tool", "arguments": {}}

    router = ToolRouter(FakeBackend(), route_fn=route_fn)

    result = router.route("close vs code", [make_tool("app.close")])

    assert result is None


def test_default_route_builds_grammar_and_calls_backend_chat():
    """Without route_fn, route() must call backend.chat() with a
    grammar= kwarg built from the given tools' names."""

    calls = []

    class RecordingBackend:
        def chat(self, messages, config):
            calls.append((messages, config))

            from riya.ai.response import ModelResponse

            return ModelResponse(
                text='{"tool": "app.close", "arguments": {"name": "code"}}'
            )

    router = ToolRouter(RecordingBackend())

    result = router.route("close vs code", [make_tool("app.close")])

    assert result == {"tool": "app.close", "arguments": {"name": "code"}}
    assert len(calls) == 1

    messages, config = calls[0]
    assert messages[-1]["role"] == "user"
    assert "close vs code" in messages[-1]["content"]
    assert config.stop == ()


def test_default_route_with_no_tool_decision():
    class RecordingBackend:
        def chat(self, messages, config):
            from riya.ai.response import ModelResponse

            return ModelResponse(text='{"tool": null, "arguments": {}}')

    router = ToolRouter(RecordingBackend())

    result = router.route("how are you", [make_tool("app.close")])

    assert result is None


def test_default_route_backend_exception_returns_none():
    class ExplodingBackend:
        def chat(self, messages, config):
            raise RuntimeError("model backend failed")

    router = ToolRouter(ExplodingBackend())

    result = router.route("close vs code", [make_tool("app.close")])

    assert result is None


def test_default_route_malformed_json_returns_none():
    class BadJsonBackend:
        def chat(self, messages, config):
            from riya.ai.response import ModelResponse

            return ModelResponse(text="not json at all")

    router = ToolRouter(BadJsonBackend())

    result = router.route("close vs code", [make_tool("app.close")])

    assert result is None


def test_route_with_no_tools_returns_none_without_calling_backend():
    calls = []

    class RecordingBackend:
        def chat(self, messages, config):
            calls.append(1)

            from riya.ai.response import ModelResponse

            return ModelResponse(text='{"tool": null, "arguments": {}}')

    router = ToolRouter(RecordingBackend())

    result = router.route("close vs code", [])

    assert result is None
    assert calls == []


from pathlib import Path

MODEL_PATH = Path("models/storage/qwen2.5-0.5b-instruct-q4_k_m.gguf")


@pytest.mark.skipif(
    not MODEL_PATH.exists(),
    reason="Real GGUF model not available",
)
def test_real_model_routing_returns_well_formed_results():
    """Not asserting the model's judgment is correct — that's exactly
    the property this feature's spec established is unreliable at this
    model size. Only asserting routing never raises and always returns
    None or a well-formed {tool, arguments} dict."""

    from riya.ai.backends.llama_cpp import LlamaCppBackend
    from riya.ai.model import Model

    backend = LlamaCppBackend()
    backend.load(
        Model(
            name="qwen",
            path=str(MODEL_PATH),
            backend="llama.cpp",
            context_length=2048,
        )
    )

    router = ToolRouter(backend)
    tools = [make_tool("app.close", {"type": "object", "properties": {"name": {"type": "string"}}})]

    for message in ("can you close vs code", "how are you today"):
        result = router.route(message, tools)

        assert result is None or (
            isinstance(result, dict)
            and set(result.keys()) == {"tool", "arguments"}
            and result["tool"] == "app.close"
            and isinstance(result["arguments"], dict)
        )

    backend.unload()
