import pytest

from riya.ai.generation import GenerationConfig
from riya.ai.model import Model
from riya.ai.response import ModelResponse
from riya.ai.testing import MockModelBackend


def create_model() -> Model:
    return Model(
        name="qwen",
        path="models/qwen.gguf",
        backend="llama.cpp",
    )


def test_backend_starts_unloaded():
    backend = MockModelBackend()

    assert backend.is_loaded() is False


def test_backend_load():
    backend = MockModelBackend()
    model = create_model()

    backend.load(model)

    assert backend.is_loaded() is True


def test_backend_unload():
    backend = MockModelBackend()
    model = create_model()

    backend.load(model)
    backend.unload()

    assert backend.is_loaded() is False
def test_backend_generate():
    backend = MockModelBackend()
    backend.load(create_model())

    response = backend.generate(
        "Hello",
        GenerationConfig(),
    )

    assert isinstance(response, ModelResponse)
    assert response.text == "Mock response to: Hello"


def test_backend_generate_without_model():
    backend = MockModelBackend()

    with pytest.raises(RuntimeError):
        backend.generate(
            "Hello",
            GenerationConfig(),
        )