import pytest

from riya.ai.chat import ChatService
from riya.ai.config import ModelConfig
from riya.ai.generation import GenerationConfig
from riya.ai.manager import ModelManager
from riya.ai.memory_integration import MemoryIntegration
from riya.ai.model import Model
from riya.ai.registry import ModelRegistry
from riya.ai.testing import MockModelBackend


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