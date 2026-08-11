from riya.ai.response import ModelResponse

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

    def generate(self, prompt, config):
        if not self.is_loaded():
            raise RuntimeError("No model loaded")

        return ModelResponse(
            text=f"Mock response to: {prompt}",
            prompt_tokens=1,
            completion_tokens=1,
            finish_reason="stop",
        )

    def stream(self, prompt, config):
        if not self.is_loaded():
            raise RuntimeError("No model loaded")

        if not prompt.strip():
            raise ValueError("Prompt cannot be empty")

        response = f"Mock response to: {prompt}"

        for word in response.split():
            yield word + " "