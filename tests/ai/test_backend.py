import pytest

from riya.ai.generation import GenerationConfig
from riya.ai.model import Model
from riya.ai.testing import MockModelBackend


def create_model():
    return Model(
        name="qwen",
        path="models/qwen.gguf",
        backend="mock",
        context_length=2048,
    )


@pytest.fixture
def backend():
    backend = MockModelBackend()
    backend.load(create_model())
    return backend


def test_backend_loaded(backend):
    assert backend.is_loaded()


def test_backend_generate(backend):
    response = backend.generate(
        "Hello",
        GenerationConfig(),
    )

    assert response.text == "Mock response to: Hello"


def test_backend_stream(backend):
    chunks = list(
        backend.stream(
            "Hello",
            GenerationConfig(),
        )
    )

    assert chunks
    assert "".join(chunks).strip() == "Mock response to: Hello"


def test_backend_rejects_empty_prompt(backend):
    with pytest.raises(ValueError):
        backend.generate("", GenerationConfig())


def test_backend_stream_rejects_empty_prompt(backend):
    with pytest.raises(ValueError):
        list(backend.stream("", GenerationConfig()))


def test_backend_unload(backend):
    backend.unload()

    assert not backend.is_loaded()


def test_generate_after_unload_fails(backend):
    backend.unload()

    with pytest.raises(RuntimeError, match="No model loaded"):
        backend.generate("Hello", GenerationConfig())


def test_stream_after_unload_fails(backend):
    backend.unload()

    with pytest.raises(RuntimeError, match="No model loaded"):
        list(backend.stream("Hello", GenerationConfig()))

def test_backend_chat(backend):
    response = backend.chat(
        [{"role": "user", "content": "Hello"}],
        GenerationConfig(),
    )

    assert response.text == "Mock response to: Hello"


def test_backend_stream_chat(backend):
    chunks = list(
        backend.stream_chat(
            [{"role": "user", "content": "Hello"}],
            GenerationConfig(),
        )
    )

    assert "".join(chunks) == "Mock response to: Hello"


def test_backend_chat_requires_loaded_model():
    backend = MockModelBackend()

    with pytest.raises(RuntimeError):
        backend.chat([{"role": "user", "content": "Hi"}], GenerationConfig())


def test_backend_chat_rejects_empty_messages(backend):
    with pytest.raises(ValueError):
        backend.chat([], GenerationConfig())
