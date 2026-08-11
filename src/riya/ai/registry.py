from __future__ import annotations

from .model import Model
from .discovery import discover_models


class ModelRegistry:
    def __init__(self):
        self._models: dict[str, Model] = {}

    def register(self, model: Model) -> None:
        if model.name in self._models:
            raise ValueError(
                f"Model already registered: {model.name}"
            )

        self._models[model.name] = model

    def unregister(self, name: str) -> None:
        if name not in self._models:
            raise KeyError(
                f"Model not found: {name}"
            )

        del self._models[name]

    def get(self, name: str) -> Model:
        if name not in self._models:
            raise KeyError(
                f"Model not found: {name}"
            )

        return self._models[name]

    def exists(self, name: str) -> bool:
        return name in self._models

    def list(self) -> list[Model]:
        return list(self._models.values())

    def clear(self) -> None:
        self._models.clear()

    def remove(self, name: str) -> None:
        if name not in self._models:
            raise KeyError(
                f"Model not found: {name}"
            )

        del self._models[name]

    def discover_and_register(
        self,
        directory,
    ) -> list[Model]:
        models = discover_models(directory)

        for model in models:
            if not self.exists(model.name):
                self.register(model)

        return models