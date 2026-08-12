import pytest

from riya.ai.generation import GenerationConfig
from riya.ai.manager import ModelManager
from riya.ai.model import Model, ModelStatus
from riya.ai.registry import ModelRegistry
from riya.ai.response import ModelResponse
from riya.ai.testing import MockModelBackend


def create_model(name: str) -> Model:
    return Model(
        name=name,
        path=f"models/{name}.gguf",
        backend="llama.cpp",
    )


@pytest.fixture
def manager():
    registry = ModelRegistry()
    backend = MockModelBackend()

    registry.register(create_model("qwen"))
    registry.register(create_model("llama"))

    return ModelManager(registry, backend)


def test_manager_starts_without_model(manager):
    assert manager.active_model is None
    assert manager.status() == "no model loaded"


def test_load_model(manager):
    model = manager.load("qwen")

    assert manager.active_model is model
    assert model.status == ModelStatus.LOADED


def test_unload_model(manager):
    model = manager.load("qwen")

    manager.unload()

    assert manager.active_model is None
    assert model.status == ModelStatus.AVAILABLE


def test_switch_model(manager):
    qwen = manager.load("qwen")
    llama = manager.use("llama")

    assert qwen.status == ModelStatus.AVAILABLE
    assert llama.status == ModelStatus.LOADED
    assert manager.active_model is llama


def test_generate(manager):
    manager.load("qwen")

    response = manager.generate("Hello")

    assert isinstance(response, ModelResponse)
    assert response.text == "Mock response to: Hello"


def test_generate_with_custom_config(manager):
    manager.load("qwen")

    config = GenerationConfig(
        temperature=0.2,
        max_tokens=50,
        top_p=0.8,
    )

    response = manager.generate("Hello", config)

    assert isinstance(response, ModelResponse)
    assert response.text == "Mock response to: Hello"


def test_generate_without_model(manager):
    with pytest.raises(RuntimeError):
        manager.generate("Hello")


def test_load_missing_model(manager):
    with pytest.raises(KeyError):
        manager.load("missing")


def test_restart_reloads_active_model(manager):
    model = manager.load("qwen")

    restarted = manager.restart()

    assert restarted is model
    assert manager.active_model is model
    assert model.status == ModelStatus.LOADED


def test_restart_without_model(manager):
    with pytest.raises(RuntimeError):
        manager.restart()