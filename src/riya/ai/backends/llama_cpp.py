from llama_cpp import Llama

from ..backend import ModelBackend
from ..model import Model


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

    def generate(self, prompt: str) -> str:
        if self._model is None:
            raise RuntimeError("No model loaded")

        if not prompt.strip():
            raise ValueError("Prompt cannot be empty")

        config = self._loaded_model.config

        response = self._model(
            prompt,
            max_tokens=config.max_tokens,
            temperature=config.temperature,
            top_p=config.top_p,
            stream=False,
        )

        return response["choices"][0]["text"].strip()