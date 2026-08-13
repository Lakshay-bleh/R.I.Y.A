from collections.abc import Iterator

from riya.ai.generation import GenerationConfig
from riya.ai.response import ModelResponse

from .model import Model


class MockModelBackend:
    def __init__(self):
        self._loaded_model: Model | None = None

    def load(self, model: Model) -> None:
        self._loaded_model = model

    def unload(self) -> None:
        self._loaded_model = None

    def is_loaded(self) -> bool:
        return self._loaded_model is not None

    def generate(
        self,
        prompt: str,
        config: GenerationConfig,
    ) -> ModelResponse:
        if not self.is_loaded():
            raise RuntimeError("No model loaded")

        if not prompt.strip():
            raise ValueError("Prompt cannot be empty")

        return ModelResponse(
            text=f"Mock response to: {prompt}",
        )

    def stream(
        self,
        prompt: str,
        config: GenerationConfig,
    ) -> Iterator[str]:
        if not self.is_loaded():
            raise RuntimeError("No model loaded")

        if not prompt.strip():
            raise ValueError("Prompt cannot be empty")

        yield f"Mock response to: {prompt}"

    def chat(
        self,
        messages: list[dict],
        config: GenerationConfig,
    ) -> ModelResponse:
        if not self.is_loaded():
            raise RuntimeError("No model loaded")

        if not messages:
            raise ValueError("Messages cannot be empty")

        return ModelResponse(
            text=f"Mock response to: {messages[-1]['content']}",
        )

    def stream_chat(
        self,
        messages: list[dict],
        config: GenerationConfig,
    ) -> Iterator[str]:
        if not self.is_loaded():
            raise RuntimeError("No model loaded")

        if not messages:
            raise ValueError("Messages cannot be empty")

        yield f"Mock response to: {messages[-1]['content']}"