import pytest

from riya.ai.generation import GenerationConfig
from riya.ai.manager import ModelManager
from riya.ai.model import Model
from riya.ai.registry import ModelRegistry
from riya.ai.testing import MockModelBackend


def create_model(name: str = "qwen") -> Model:
    return Model(
        name=name,
        path=f"models/{name}.gguf",
        backend="llama.cpp",
    )


@pytest.fixture
def manager():
    registry = ModelRegistry()
    backend = MockModelBackend()

    registry.register(create_model())

    return ModelManager(registry, backend)


def test_stream(manager):
    manager.load("qwen")

    chunks = list(
        manager.stream(
            "Hello",
            GenerationConfig(),
        )
    )

    assert chunks
    assert "".join(chunks).strip() == "Mock response to: Hello"


def test_stream_with_default_config(manager):
    manager.load("qwen")

    chunks = list(manager.stream("Hello"))

    assert chunks
    assert "".join(chunks).strip() == "Mock response to: Hello"


def test_stream_without_model(manager):
    with pytest.raises(RuntimeError):
        list(manager.stream("Hello"))


def test_stream_empty_prompt(manager):
    manager.load("qwen")

    with pytest.raises(ValueError):
        list(manager.stream(""))