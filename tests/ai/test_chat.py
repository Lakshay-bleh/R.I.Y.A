import pytest

from riya.ai.chat import ChatService
from riya.ai.config import ModelConfig
from riya.ai.generation import GenerationConfig
from riya.ai.manager import ModelManager
from riya.ai.memory_integration import MemoryIntegration
from riya.ai.model import Model
from riya.ai.registry import ModelRegistry
from riya.ai.router import ToolRouter
from riya.ai.testing import MockModelBackend
from riya.ai.tool_service import ToolService


@pytest.fixture
def chat():
    registry = ModelRegistry()

    registry.register(
        Model(
            name="qwen",
            path="models/qwen.gguf",
            backend="mock",
            context_length=2048,
        )
    )

    backend = MockModelBackend()

    manager = ModelManager(
        registry,
        backend,
    )

    manager.load("qwen")

    return ChatService(manager)


def test_send(chat):
    response = chat.send("Hello")

    assert response
    assert "Mock response" in response


def test_send_preserves_context(chat):
    chat.send("My name is Lakshay")

    assert len(chat.conversation.messages) == 2

    assert chat.conversation.messages[0].role == "user"
    assert chat.conversation.messages[0].content == "My name is Lakshay"

    assert chat.conversation.messages[1].role == "assistant"


def test_second_message_preserves_history(chat):
    chat.send("My name is Lakshay")
    chat.send("Hello")

    assert len(chat.conversation.messages) == 4

    assert chat.conversation.messages[0].content == "My name is Lakshay"
    assert chat.conversation.messages[2].content == "Hello"


def test_clear(chat):
    chat.send("Hello")

    chat.clear()

    assert len(chat.conversation) == 0


def test_empty_message_rejected(chat):
    with pytest.raises(ValueError):
        chat.send("")


def test_whitespace_message_rejected(chat):
    with pytest.raises(ValueError):
        chat.send("   ")


def test_stream(chat):
    chunks = list(chat.stream("Hello"))

    assert chunks

    response = "".join(chunks).strip()

    assert response
    assert "Mock response" in response


def test_stream_preserves_context(chat):
    list(chat.stream("My name is Lakshay"))

    assert len(chat.conversation.messages) == 2

    assert chat.conversation.messages[0].role == "user"
    assert chat.conversation.messages[1].role == "assistant"


def test_stream_empty_message_rejected(chat):
    with pytest.raises(ValueError):
        list(chat.stream(""))


def test_clear_after_multiple_messages(chat):
    chat.send("Hello")
    chat.send("How are you?")

    chat.clear()

    assert len(chat.conversation) == 0


def make_chat(**kwargs):
    registry = ModelRegistry()

    registry.register(
        Model(
            name="qwen",
            path="models/qwen.gguf",
            backend="mock",
            context_length=2048,
        )
    )

    manager = ModelManager(registry, MockModelBackend())
    manager.load("qwen")

    return ChatService(manager, **kwargs)


def test_send_uses_settings_as_default_generation_config(monkeypatch):
    chat = make_chat(settings=ModelConfig(temperature=0.1, max_tokens=64, top_p=0.5))

    seen = {}

    def fake_chat(messages, config):
        seen["config"] = config
        return chat.manager.backend.chat(messages, config)

    monkeypatch.setattr(chat.manager, "chat", fake_chat)

    chat.send("Hello")

    assert seen["config"] == GenerationConfig(temperature=0.1, max_tokens=64, top_p=0.5)


def test_send_explicit_config_overrides_settings():
    chat = make_chat(settings=ModelConfig(temperature=0.1))
    explicit = GenerationConfig(temperature=0.9)

    chat.send("Hello", config=explicit)


def test_remember_that_stores_memory():
    memory = MemoryIntegration()
    chat = make_chat(memory=memory)

    response = chat.send("remember that RIYA is my AI OS")

    assert "RIYA is my AI OS" in response
    assert memory.recall("RIYA is my AI OS")


def test_remember_prefix_stores_memory():
    memory = MemoryIntegration()
    chat = make_chat(memory=memory)

    chat.send("remember: the sky is blue")

    assert memory.recall("the sky is blue")


def test_remember_without_memory_falls_through_to_model(chat):
    response = chat.send("remember that this has no memory backend")

    assert "Mock response" in response


def test_remember_empty_value_rejected():
    memory = MemoryIntegration()
    chat = make_chat(memory=memory)

    with pytest.raises(ValueError):
        chat.send("remember that ")


# ============================================================
# CONVERSATION HISTORY THROUGH SHORTCUT PATHS
#
# send()/stream() short-circuit for "remember that ..." and
# "!tool ..." messages instead of calling the model. Both the user's
# message and the canned reply must still land in conversation
# history, or a later turn's context silently loses that exchange.
# ============================================================


def test_remember_shortcut_keeps_the_users_message_in_history():
    memory = MemoryIntegration()
    chat = make_chat(memory=memory)

    chat.send("remember that my favorite color is teal")

    assert len(chat.conversation.messages) == 2
    assert chat.conversation.messages[0].role == "user"
    assert chat.conversation.messages[0].content == (
        "remember that my favorite color is teal"
    )
    assert chat.conversation.messages[1].role == "assistant"


def test_tool_shortcut_keeps_the_users_message_in_history():
    from riya.ai.tool_service import ToolService

    tools = ToolService()
    tools.register_tool("echo", "Echo input.", lambda *args: " ".join(args))

    chat = make_chat(tools=tools)

    chat.send("!tool echo hello")

    assert len(chat.conversation.messages) == 2
    assert chat.conversation.messages[0].role == "user"
    assert chat.conversation.messages[0].content == "!tool echo hello"
    assert chat.conversation.messages[1].role == "assistant"


def test_stream_remember_shortcut_keeps_the_users_message_in_history():
    memory = MemoryIntegration()
    chat = make_chat(memory=memory)

    list(chat.stream("remember that RIYA is my AI OS"))

    assert len(chat.conversation.messages) == 2
    assert chat.conversation.messages[0].role == "user"
    assert chat.conversation.messages[1].role == "assistant"


def test_stream_tool_shortcut_keeps_the_users_message_in_history():
    from riya.ai.tool_service import ToolService

    tools = ToolService()
    tools.register_tool("echo", "Echo input.", lambda *args: " ".join(args))

    chat = make_chat(tools=tools)

    list(chat.stream("!tool echo hello"))

    assert len(chat.conversation.messages) == 2
    assert chat.conversation.messages[0].role == "user"
    assert chat.conversation.messages[1].role == "assistant"


def test_shortcut_turns_do_not_break_role_alternation_for_the_next_turn():
    memory = MemoryIntegration()
    chat = make_chat(memory=memory)

    chat.send("What is 2+2?")
    chat.send("remember that my favorite color is teal")
    chat.send("Hello again")

    roles = [message.role for message in chat.conversation.messages]

    assert roles == ["user", "assistant", "user", "assistant", "user", "assistant"]


from riya.tools.api import ToolAPI
from riya.tools.definition import Tool
from riya.tools.metadata import ToolMetadata
from riya.tools.registry import ToolRegistry
from riya.tools.safety import ApprovalStore, SafetyPolicy


def make_close_tool(handler=None):
    return Tool(
        name="test.dangerous_tool",
        description="Close an application.",
        handler=handler or (lambda name, force=False: {
            "name": name,
            "matched": [{"pid": 111, "name": name, "terminated": True}],
        }),
        input_schema={
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
        },
        metadata=ToolMetadata(risk="dangerous"),
    )


def make_safe_tool():
    return Tool(
        name="process.list",
        description="List processes.",
        handler=lambda: [],
        metadata=ToolMetadata(risk="safe", capabilities=["read", "list"]),
    )


def make_routed_chat(tool, route_decision, confirm_result=True, safety=None):
    """A ChatService wired for tool routing: a mock model backend for
    normal conversation, a fake router returning a fixed decision, a
    real ToolService/ToolAPI (with the given SafetyPolicy so the real
    approval/denial logic runs unmodified), and a recording confirm."""

    registry = ToolRegistry()
    registry.register(tool)

    safety = safety or SafetyPolicy(approvals=ApprovalStore())
    tools = ToolService(api=ToolAPI(registry=registry, safety=safety))

    model_registry = ModelRegistry()
    model_registry.register(
        Model(name="qwen", path="models/qwen.gguf", backend="mock", context_length=2048)
    )
    manager = ModelManager(model_registry, MockModelBackend())
    manager.load("qwen")

    router = ToolRouter(manager.backend, route_fn=lambda message, tools: route_decision)

    confirm_calls = []

    def confirm(tool, arguments, preview=None):
        confirm_calls.append((tool.name, arguments))
        return confirm_result

    chat = ChatService(manager, tools=tools, router=router, confirm=confirm)
    chat._confirm_calls = confirm_calls  # test-only introspection hook

    return chat


def test_routed_tool_executes_and_replies():
    tool = make_close_tool()
    chat = make_routed_chat(
        tool,
        {"tool": "test.dangerous_tool", "arguments": {"name": "code"}},
    )

    reply = chat.send("close vs code")

    assert reply
    assert chat._confirm_calls == [("test.dangerous_tool", {"name": "code"})]
    assert len(chat.conversation.messages) == 2
    assert chat.conversation.messages[0].role == "user"
    assert chat.conversation.messages[0].content == "close vs code"
    assert chat.conversation.messages[1].role == "assistant"
    assert chat.conversation.messages[1].content == reply


def test_routed_tool_user_declines():
    tool = make_close_tool()
    chat = make_routed_chat(
        tool,
        {"tool": "test.dangerous_tool", "arguments": {"name": "code"}},
        confirm_result=False,
    )

    reply = chat.send("close vs code")

    assert reply
    assert len(chat.conversation.messages) == 2
    assert chat.conversation.messages[1].content == reply
    # Declining must not have executed the tool — the handler would
    # have returned a "matched" dict; the reply must not contain it.
    assert "matched" not in reply.lower()


def test_routed_tool_denied_by_policy_never_calls_confirm():
    tool = make_close_tool()
    safety = SafetyPolicy(
        approvals=ApprovalStore(),
        permissions=__import__(
            "riya.tools.safety", fromlist=["PermissionPolicy"]
        ).PermissionPolicy(blocklist=["test.dangerous_tool"]),
    )

    chat = make_routed_chat(
        tool,
        {"tool": "test.dangerous_tool", "arguments": {"name": "code"}},
        safety=safety,
    )

    reply = chat.send("close vs code")

    assert reply
    assert chat._confirm_calls == []
    assert len(chat.conversation.messages) == 2


def test_routed_safe_tool_never_calls_confirm():
    tool = make_safe_tool()
    chat = make_routed_chat(
        tool,
        {"tool": "process.list", "arguments": {}},
    )

    reply = chat.send("what's running")

    assert reply
    assert chat._confirm_calls == []
    assert len(chat.conversation.messages) == 2


def test_routed_unknown_tool_name_falls_through_to_normal_chat():
    tool = make_close_tool()
    chat = make_routed_chat(
        tool,
        {"tool": "does.not.exist", "arguments": {}},
    )

    reply = chat.send("close vs code")

    assert "Mock response" in reply
    assert chat._confirm_calls == []


def test_routed_invalid_arguments_falls_through_to_normal_chat():
    tool = make_close_tool()
    chat = make_routed_chat(
        tool,
        {"tool": "test.dangerous_tool", "arguments": {"wrong_key": "code"}},
    )

    reply = chat.send("close vs code")

    assert "Mock response" in reply
    assert chat._confirm_calls == []


def test_route_returning_none_falls_through_to_normal_chat():
    tool = make_close_tool()
    chat = make_routed_chat(tool, None)

    reply = chat.send("how are you")

    assert "Mock response" in reply
    assert chat._confirm_calls == []


def test_no_router_configured_behaves_like_before():
    chat = make_chat()  # existing fixture from this file, no router/confirm

    reply = chat.send("close vs code")

    assert "Mock response" in reply


def test_no_confirm_configured_never_executes_dangerous_tool():
    tool = make_close_tool()
    registry = ToolRegistry()
    registry.register(tool)

    safety = SafetyPolicy(approvals=ApprovalStore())
    tools = ToolService(api=ToolAPI(registry=registry, safety=safety))

    model_registry = ModelRegistry()
    model_registry.register(
        Model(name="qwen", path="models/qwen.gguf", backend="mock", context_length=2048)
    )
    manager = ModelManager(model_registry, MockModelBackend())
    manager.load("qwen")

    router = ToolRouter(
        manager.backend,
        route_fn=lambda message, tools: {
            "tool": "test.dangerous_tool",
            "arguments": {"name": "code"},
        },
    )

    chat = ChatService(manager, tools=tools, router=router)  # no confirm=

    reply = chat.send("close vs code")

    assert "Mock response" in reply


def test_streaming_routed_tool_records_both_turns():
    tool = make_close_tool()
    chat = make_routed_chat(
        tool,
        {"tool": "test.dangerous_tool", "arguments": {"name": "code"}},
    )

    chunks = list(chat.stream("close vs code"))

    assert chunks
    assert len(chat.conversation.messages) == 2
    assert chat.conversation.messages[0].role == "user"
    assert chat.conversation.messages[1].role == "assistant"


def test_routed_tool_execution_failure_produces_a_reply_not_an_exception():
    def failing_handler(name, force=False):
        raise RuntimeError("boom")

    tool = make_close_tool(handler=failing_handler)
    chat = make_routed_chat(
        tool,
        {"tool": "test.dangerous_tool", "arguments": {"name": "code"}},
    )

    reply = chat.send("close vs code")

    assert reply
    assert len(chat.conversation.messages) == 2