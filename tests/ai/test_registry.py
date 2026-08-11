import pytest

from riya.ai.model import Model
from riya.ai.registry import ModelRegistry


def create_model(name: str) -> Model:
    return Model(
        name=name,
        path=f"models/{name}.gguf",
        backend="llama.cpp",
    )


def test_register_model():
    registry = ModelRegistry()
    model = create_model("qwen")

    registry.register(model)

    assert registry.exists("qwen")
    assert registry.get("qwen") is model


def test_register_duplicate_model():
    registry = ModelRegistry()
    model = create_model("qwen")

    registry.register(model)

    with pytest.raises(ValueError):
        registry.register(model)


def test_get_missing_model():
    registry = ModelRegistry()

    with pytest.raises(KeyError):
        registry.get("qwen")


def test_unregister_model():
    registry = ModelRegistry()
    model = create_model("qwen")

    registry.register(model)
    registry.unregister("qwen")

    assert not registry.exists("qwen")


def test_list_models():
    registry = ModelRegistry()

    registry.register(create_model("qwen"))
    registry.register(create_model("llama"))

    models = registry.list()

    assert len(models) == 2
    assert {model.name for model in models} == {"qwen", "llama"}


def test_clear_registry():
    registry = ModelRegistry()

    registry.register(create_model("qwen"))
    registry.register(create_model("llama"))

    registry.clear()

    assert registry.list() == []