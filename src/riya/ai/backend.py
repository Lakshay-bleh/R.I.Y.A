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
