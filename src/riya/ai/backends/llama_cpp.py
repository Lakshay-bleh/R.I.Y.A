from llama_cpp import Llama

from riya.ai.generation import GenerationConfig
from riya.ai.response import ModelResponse

from ..backend import ModelBackend
from ..model import Model
from collections.abc import Iterator

class LlamaCppBackend(ModelBackend):
    def __init__(self):
        self._model: Llama | None = None
        self._loaded_model: Model | None = None

    def load(self, model: Model) -> None:
        if self._model is not None:
            self.unload()

        self._model = Llama(
            model_path=model.path,
            n_ctx=model.context_length,
            verbose=False,
        )

        self._loaded_model = model

    def unload(self) -> None:
        self._model = None
        self._loaded_model = None

    def is_loaded(self) -> bool:
        return self._model is not None

    def generate(
        self,
        prompt: str,
        config: GenerationConfig,
    ) -> ModelResponse:
        if self._model is None:
            raise RuntimeError("No model loaded")

        if not prompt.strip():
            raise ValueError("Prompt cannot be empty")

        response = self._model(
            prompt,
            max_tokens=config.max_tokens,
            temperature=config.temperature,
            top_p=config.top_p,
            stream=False,
        )

        choice = response["choices"][0]

        usage = response.get("usage", {})

        return ModelResponse(
            text=choice["text"].strip(),
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            finish_reason=choice.get("finish_reason"),
        )

    def stream(
        self,
        prompt: str,
        config: GenerationConfig,
    ) -> Iterator[str]:
        if self._model is None:
            raise RuntimeError("No model loaded")

        if not prompt.strip():
            raise ValueError("Prompt cannot be empty")

        response = self._model(
            prompt,
            max_tokens=config.max_tokens,
            temperature=config.temperature,
            top_p=config.top_p,
            stream=True,
        )

        for chunk in response:
            text = chunk["choices"][0]["text"]

            if text:
                yield text