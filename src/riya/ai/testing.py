from .backend import ModelBackend
from .model import Model


class MockModelBackend(ModelBackend):
    def __init__(self):
        self._model: Model | None = None

    def load(self, model: Model) -> None:
        self._model = model

    def unload(self) -> None:
        self._model = None

    def is_loaded(self) -> bool:
        return self._model is not None

    def generate(self, prompt: str) -> str:
        if not self.is_loaded():
            raise RuntimeError("No model loaded")

        return f"Mock response to: {prompt}"