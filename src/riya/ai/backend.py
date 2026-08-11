from abc import ABC, abstractmethod

from riya.ai.generation import GenerationConfig
from riya.ai.response import ModelResponse

from .model import Model
from collections.abc import Iterator


class ModelBackend(ABC):
    @abstractmethod
    def load(self, model: Model) -> None:
        """Load a model into the backend."""
        raise NotImplementedError

    @abstractmethod
    def unload(self) -> None:
        """Unload the current model."""
        raise NotImplementedError

    @abstractmethod
    def is_loaded(self) -> bool:
        """Return whether a model is currently loaded."""
        raise NotImplementedError

    @abstractmethod
    def generate(
        self,
        prompt: str,
        config: GenerationConfig,
    ) -> ModelResponse:
        pass

    @abstractmethod
    def stream(
        self,
        prompt: str,
        config: GenerationConfig,
    ) -> Iterator[str]:
        pass