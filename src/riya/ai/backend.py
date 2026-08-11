from abc import ABC, abstractmethod

from .model import Model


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
    def generate(self, prompt: str) -> str:
        """Generate a response from a prompt."""
        raise NotImplementedError