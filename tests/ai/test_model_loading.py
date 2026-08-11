import pytest

from riya.ai.manager import ModelManager
from riya.ai.model import Model, ModelStatus
from riya.ai.registry import ModelRegistry
from riya.ai.testing import MockModelBackend


def create_model(name="qwen"):
    return Model(
        name=name,
        path=f"models/{name}.gguf",
        backend="mock",
        context_length=2048,
    )


def test_model_starts_available():
    model = create_model()

    assert model.status == ModelStatus.AVAILABLE


def test_model_becomes_loaded():
    registry = ModelRegistry()
    registry.register(create_model())

    backend = MockModelBackend()
    manager = ModelManager(registry, backend)

    model = manager.load("qwen")

    assert model.status == ModelStatus.LOADED
    assert backend.is_loaded()


def test_model_becomes_available_after_unload():
    registry = ModelRegistry()

    model = create_model()
    registry.register(model)

    backend = MockModelBackend()
    manager = ModelManager(registry, backend)

    manager.load("qwen")
    manager.unload()

    assert model.status == ModelStatus.AVAILABLE
    assert not backend.is_loaded()


def test_loading_second_model_unloads_first():
    registry = ModelRegistry()

    qwen = create_model("qwen")
    llama = create_model("llama")

    registry.register(qwen)
    registry.register(llama)

    backend = MockModelBackend()
    manager = ModelManager(registry, backend)

    manager.load("qwen")
    manager.load("llama")

    assert qwen.status == ModelStatus.AVAILABLE
    assert llama.status == ModelStatus.LOADED
    assert manager.active_model is llama