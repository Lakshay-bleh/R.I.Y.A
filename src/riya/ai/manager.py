from collections.abc import Iterator

from riya.ai.generation import GenerationConfig
from riya.ai.response import ModelResponse

from .backend import ModelBackend
from .model import Model, ModelStatus
from .registry import ModelRegistry


class ModelManager:
    def __init__(
        self,
        registry: ModelRegistry,
        backend: ModelBackend,
    ):
        self.registry = registry
        self.backend = backend
        self._active_model: Model | None = None

    @property
    def active_model(self) -> Model | None:
        return self._active_model

    def load(self, name: str) -> Model:
        model = self.registry.get(name)

        if self._active_model is not None:
            self.unload()

        model.status = ModelStatus.LOADING

        try:
            self.backend.load(model)
        except Exception:
            model.status = ModelStatus.AVAILABLE
            raise

        model.status = ModelStatus.LOADED
        self._active_model = model

        return model

    def unload(self) -> None:
        if self._active_model is None:
            return

        model = self._active_model
        model.status = ModelStatus.UNLOADING

        try:
            self.backend.unload()
        finally:
            model.status = ModelStatus.AVAILABLE
            self._active_model = None

    def use(self, name: str) -> Model:
        return self.load(name)

    def restart(self) -> Model:
        if self._active_model is None:
            raise RuntimeError("No model loaded")

        name = self._active_model.name
        self.unload()

        return self.load(name)

    def status(self) -> str:
        if self._active_model is None:
            return "no model loaded"

        return self._active_model.status.value

    def generate(
        self,
        prompt: str,
        config: GenerationConfig | None = None,
    ) -> ModelResponse:
        if self._active_model is None:
            raise RuntimeError("No model loaded")

        if config is None:
            config = GenerationConfig()

        return self.backend.generate(prompt, config)

    def stream(
        self,
        prompt: str,
        config: GenerationConfig | None = None,
    ) -> Iterator[str]:
        if self._active_model is None:
            raise RuntimeError("No model loaded")

        if config is None:
            config = GenerationConfig()

        return self.backend.stream(prompt, config)

    def chat(
        self,
        messages: list[dict],
        config: GenerationConfig | None = None,
    ) -> ModelResponse:
        if self._active_model is None:
            raise RuntimeError("No model loaded")

        if config is None:
            config = GenerationConfig()

        return self.backend.chat(messages, config)

    def stream_chat(
        self,
        messages: list[dict],
        config: GenerationConfig | None = None,
    ) -> Iterator[str]:
        if self._active_model is None:
            raise RuntimeError("No model loaded")

        if config is None:
            config = GenerationConfig()

        return self.backend.stream_chat(messages, config)