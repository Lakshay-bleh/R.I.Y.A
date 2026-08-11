import pytest

from riya.ai.model import Model, ModelStatus
from riya.ai.registry import ModelRegistry


def create_model(name="qwen"):
    return Model(
        name=name,
        path=f"models/{name}.gguf",
        backend="llama.cpp",
        context_length=2048,
    )


def test_register_model():
    registry = ModelRegistry()

    model = create_model()
    registry.register(model)

    assert registry.get("qwen") is model


def test_register_multiple_models():
    registry = ModelRegistry()

    qwen = create_model("qwen")
    llama = create_model("llama")

    registry.register(qwen)
    registry.register(llama)

    assert registry.get("qwen") is qwen
    assert registry.get("llama") is llama


def test_get_missing_model():
    registry = ModelRegistry()

    with pytest.raises(KeyError):
        registry.get("missing")


def test_duplicate_model_rejected():
    registry = ModelRegistry()

    registry.register(create_model("qwen"))

    with pytest.raises((ValueError, KeyError)):
        registry.register(create_model("qwen"))


def test_list_models():
    registry = ModelRegistry()

    registry.register(create_model("qwen"))
    registry.register(create_model("llama"))

    models = registry.list()

    assert len(models) == 2
    assert all(isinstance(model, Model) for model in models)


def test_model_default_status():
    model = create_model()

    assert model.status == ModelStatus.AVAILABLE