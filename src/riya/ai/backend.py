from abc import ABC, abstractmethod
from collections.abc import Iterator

from riya.ai.generation import GenerationConfig
from riya.ai.response import ModelResponse

from .model import Model


class ModelBackend(ABC):

    @abstractmethod
    def load(self, model: Model) -> None:
        raise NotImplementedError

    @abstractmethod
    def unload(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def is_loaded(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def generate(
        self,
        prompt: str,
        config: GenerationConfig,
    ) -> ModelResponse:
        raise NotImplementedError

    @abstractmethod
    def stream(
        self,
        prompt: str,
        config: GenerationConfig,
    ) -> Iterator[str]:
        raise NotImplementedError

    @abstractmethod
    def chat(
        self,
        messages: list[dict],
        config: GenerationConfig,
    ) -> ModelResponse:
        """Generate a reply to a message list using the model's own
        chat template, rather than a hand-built text prompt."""

        raise NotImplementedError

    @abstractmethod
    def stream_chat(
        self,
        messages: list[dict],
        config: GenerationConfig,
    ) -> Iterator[str]:
        raise NotImplementedError


    # Optional: native tool calling. Backends that can do it override
    # chat_with_tools() and set supports_tools = True; the agent falls
    # back to a JSON-in-text protocol for the ones that cannot (local GGUF).
    supports_tools = False

    def chat_with_tools(
        self,
        messages: list[dict],
        tools: list[dict],
        config: GenerationConfig | None = None,
    ):
        raise NotImplementedError(
            f"{type(self).__name__} has no native tool calling"
        )
