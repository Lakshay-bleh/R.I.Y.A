from collections.abc import Iterator

from llama_cpp import Llama

from riya.ai.generation import GenerationConfig
from riya.ai.response import ModelResponse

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

    def generate(
        self,
        messages: list[dict[str, str]],
        config: GenerationConfig,
    ) -> ModelResponse:

        if self._model is None:
            raise RuntimeError("No model loaded")

        if not messages:
            raise ValueError("Messages cannot be empty")

        response = self._model.create_chat_completion(
            messages=messages,
            max_tokens=config.max_tokens,
            temperature=config.temperature,
            top_p=config.top_p,
            stream=False,
        )

        choice = response["choices"][0]

        message = choice.get("message", {})
        text = message.get("content", "")

        usage = response.get("usage", {})

        return ModelResponse(
            text=text.strip(),
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            finish_reason=choice.get("finish_reason"),
        )

    def stream(
        self,
        messages: list[dict[str, str]],
        config: GenerationConfig,
    ) -> Iterator[str]:

        if self._model is None:
            raise RuntimeError("No model loaded")

        if not messages:
            raise ValueError("Messages cannot be empty")

        response = self._model.create_chat_completion(
            messages=messages,
            max_tokens=config.max_tokens,
            temperature=config.temperature,
            top_p=config.top_p,
            stream=True,
        )

        for chunk in response:
            choices = chunk.get("choices", [])

            if not choices:
                continue

            delta = choices[0].get("delta", {})
            text = delta.get("content", "")

            if text:
                yield text

    def generate_chat(
        self,
        messages: list[dict[str, str]],
        config: GenerationConfig,
    ) -> ModelResponse:
        if self._model is None:
            raise RuntimeError("No model loaded")

        if not messages:
            raise ValueError("Messages cannot be empty")

        response = self._model.create_chat_completion(
            messages=messages,
            max_tokens=config.max_tokens,
            temperature=config.temperature,
            top_p=config.top_p,
            stream=False,
        )

        choice = response["choices"][0]
        message = choice.get("message", {})

        usage = response.get("usage", {})

        return ModelResponse(
            text=message.get("content", "").strip(),
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            finish_reason=choice.get("finish_reason"),
        )


    def stream_chat(
        self,
        messages: list[dict[str, str]],
        config: GenerationConfig,
    ) -> Iterator[str]:
        if self._model is None:
            raise RuntimeError("No model loaded")

        if not messages:
            raise ValueError("Messages cannot be empty")

        response = self._model.create_chat_completion(
            messages=messages,
            max_tokens=config.max_tokens,
            temperature=config.temperature,
            top_p=config.top_p,
            stream=True,
        )

        for chunk in response:
            choices = chunk.get("choices", [])

            if not choices:
                continue

            delta = choices[0].get("delta", {})
            text = delta.get("content", "")

            if text:
                yield text