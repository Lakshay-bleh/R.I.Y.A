import pytest

from riya.ai.generation import GenerationConfig
from riya.ai.model import Model, ModelStatus
from riya.ai.manager import ModelManager
from riya.ai.registry import ModelRegistry
from riya.ai.testing import MockModelBackend


def create_model(name="qwen"):
    return Model(
        name=name,
        path=f"models/{name}.gguf",
        backend="mock",
        context_length=2048,
    )


@pytest.fixture
def manager():
    registry = ModelRegistry()

    registry.register(create_model("qwen"))
    registry.register(create_model("llama"))

    backend = MockModelBackend()

    return ModelManager(registry, backend)


def test_no_active_model_initially(manager):
    assert manager.active_model is None


def test_load_model(manager):
    model = manager.load("qwen")

    assert model.name == "qwen"
    assert manager.active_model is model
    assert model.status == ModelStatus.LOADED


def test_backend_loaded(manager):
    manager.load("qwen")

    assert manager.backend.is_loaded()


def test_status_when_loaded(manager):
    manager.load("qwen")

    assert manager.status() == ModelStatus.LOADED.value


def test_status_when_no_model_loaded(manager):
    assert manager.status() == "no model loaded"


def test_unload(manager):
    manager.load("qwen")
    manager.unload()

    assert manager.active_model is None
    assert not manager.backend.is_loaded()


def test_unload_without_model(manager):
    manager.unload()

    assert manager.active_model is None


def test_use_loads_model(manager):
    model = manager.use("qwen")

    assert model.name == "qwen"
    assert manager.active_model is model


def test_switch_model(manager):
    first = manager.load("qwen")
    second = manager.load("llama")

    assert first.status == ModelStatus.AVAILABLE
    assert second.status == ModelStatus.LOADED
    assert manager.active_model is second


def test_missing_model_raises(manager):
    with pytest.raises(KeyError):
        manager.load("missing")


def test_generate(manager):
    manager.load("qwen")

    response = manager.generate("Hello")

    assert response.text == "Mock response to: Hello"


def test_generate_with_custom_config(manager):
    manager.load("qwen")

    config = GenerationConfig(
        temperature=0.2,
        max_tokens=50,
        top_p=0.8,
    )

    response = manager.generate("Hello", config)

    assert response.text == "Mock response to: Hello"


def test_generate_without_model_fails(manager):
    with pytest.raises(RuntimeError, match="No model loaded"):
        manager.generate("Hello")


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


def test_stream_without_model_fails(manager):
    with pytest.raises(RuntimeError, match="No model loaded"):
        list(manager.stream("Hello"))