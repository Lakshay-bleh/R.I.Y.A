from pathlib import Path

from riya.ai.cache import ModelCache
from riya.ai.model import Model
from riya.ai.model_service import ModelService
from riya.ai.registry import ModelRegistry
from riya.ai.storage import ModelStorage
from riya.ai.testing import MockModelBackend


def test_model_service_remove_and_cache(tmp_path):
    registry = ModelRegistry()
    registry.register(
        Model(name="qwen", path=str(tmp_path / "qwen.gguf"), backend="llama.cpp")
    )

    cache = ModelCache(tmp_path / "cache")
    storage = ModelStorage(tmp_path / "storage")
    service = ModelService(registry, cache, storage)

    src = tmp_path / "source.gguf"
    src.write_bytes(b"data")

    cached_path = service.cache.put("qwen", src)

    assert cached_path.exists()
    assert service.cache.contains("qwen")

    stored_model = service.store_model(src, "qwen")
    assert stored_model.name == "qwen"
    assert Path(stored_model.path).exists()

    service.remove("qwen")
    assert not Path(stored_model.path).exists()


def test_model_service_remove_storage_only_model(tmp_path):
    registry = ModelRegistry()
    cache = ModelCache(tmp_path / "cache")
    storage = ModelStorage(tmp_path / "storage")
    service = ModelService(registry, cache, storage)

    src = tmp_path / "source.gguf"
    src.write_bytes(b"data")

    stored_model = storage.store_from_path(src, name="qwen")
    assert Path(stored_model.path).exists()

    service.remove("qwen")
    assert not Path(stored_model.path).exists()
