import pytest

from riya.ai.chat import ChatService
from riya.ai.manager import ModelManager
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