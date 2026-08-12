from pathlib import Path

from .cache import ModelCache
from .metadata import get_metadata
from .registry import ModelRegistry
from .storage import ModelStorage


class ModelService:
    def __init__(
        self,
        registry: ModelRegistry,
        cache: ModelCache,
        storage: ModelStorage | None = None,
    ):
        self.registry = registry
        self.cache = cache
        self.storage = storage or ModelStorage("models")

    def remove(self, name: str) -> None:
        model = None

        if self.registry.exists(name):
            model = self.registry.get(name)
        else:
            model = self.storage.get(name)

        if model is None:
            raise FileNotFoundError(f"Model not found: {name}")

        path = Path(model.path)

        if path.exists():
            path.unlink()

        try:
            self.cache.remove(name)
        except FileNotFoundError:
            pass

        try:
            if self.storage.metadata(name) or self.storage.exists(name):
                self.storage.remove(name)
        except FileNotFoundError:
            pass

        if self.registry.exists(name):
            self.registry.unregister(name)

    def cache_model(self, name: str, source: str | Path) -> Path:
        self.cache.ensure()
        return self.cache.put(name, source)

    def store_model(self, source: str | Path, name: str | None = None):
        return self.storage.store_from_path(source, name=name)

    def get_model_metadata(self, name: str):
        try:
            model = self.registry.get(name)
        except KeyError:
            model = self.storage.get(name)

        if model is None:
            raise KeyError(f"Model not found: {name}")

        return get_metadata(model)
