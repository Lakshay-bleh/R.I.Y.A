import pytest

from riya.ai.chat import ChatService
from riya.ai.manager import ModelManager
from riya.ai.model import Model
from riya.ai.registry import ModelRegistry
from riya.ai.testing import MockModelBackend


def create_model() -> Model:
    return Model(
        name="qwen",
        path="models/qwen.gguf",
        backend="llama.cpp",
    )


@pytest.fixture
def chat():
    registry = ModelRegistry()
    backend = MockModelBackend()

    registry.register(create_model())

    manager = ModelManager(registry, backend)
    manager.load("qwen")

    return ChatService(manager)


def test_chat_starts_empty(chat):
    assert len(chat.conversation) == 0


def test_send(chat):
    response = chat.send("Hello")

    assert response == "Mock response to: User: Hello"

    assert len(chat.conversation) == 2


def test_send_preserves_context(chat):
    chat.send("My name is Lakshay")

    response = chat.send("What is my name?")

    assert response.startswith("Mock response to:")
    assert len(chat.conversation) == 4


def test_clear(chat):
    chat.send("Hello")

    chat.clear()

    assert len(chat.conversation) == 0


def test_empty_message(chat):
    with pytest.raises(ValueError):
        chat.send("")

def test_stream(chat):
    chunks = list(chat.stream("Hello"))

    assert chunks
    assert "".join(chunks).strip() == "Mock response to: User: Hello"

    assert len(chat.conversation) == 2


def test_stream_preserves_context(chat):
    list(chat.stream("My name is Lakshay"))

    chunks = list(chat.stream("What is my name?"))

    assert chunks
    assert len(chat.conversation) == 4


def test_stream_empty_message(chat):
    with pytest.raises(ValueError):
        list(chat.stream(""))