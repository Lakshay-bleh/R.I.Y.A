from pathlib import Path

from .cache import ModelCache
from .registry import ModelRegistry


class ModelService:
    def __init__(
        self,
        registry: ModelRegistry,
        cache: ModelCache,
    ):
        self.registry = registry
        self.cache = cache

    def remove(self, name: str) -> None:
        model = self.registry.get(name)

        path = Path(model.path)

        if path.exists():
            path.unlink()

        try:
            self.registry.remove(name)
        except AttributeError:
            pass