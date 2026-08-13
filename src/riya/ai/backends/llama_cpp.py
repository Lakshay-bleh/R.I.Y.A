from collections.abc import Iterator

from llama_cpp import Llama

from riya.ai.generation import GenerationConfig
from riya.ai.metrics import DEFAULT_METRICS
from riya.ai.model_config import ModelConfig
from riya.ai.response import ModelResponse

from ..backend import ModelBackend
from ..model import Model


class LlamaCppBackend(ModelBackend):
    def __init__(self, config: ModelConfig | None = None):
        self.config = config or ModelConfig()
        self._model: Llama | None = None
        self._loaded_model: Model | None = None

    def _build(self, model: Model, gpu_layers: int) -> Llama:
        kwargs = {
            "model_path": model.path,
            "n_ctx": model.context_length,
            "n_gpu_layers": gpu_layers,
            "n_batch": self.config.batch_size,
            "verbose": False,
        }

        if self.config.threads is not None:
            kwargs["n_threads"] = self.config.threads

        return Llama(**kwargs)

    def load(self, model: Model) -> None:
        if self._model is not None:
            self.unload()

        with DEFAULT_METRICS.time("model_load"):
            try:
                self._model = self._build(model, self.config.gpu_layers)
            except Exception:
                if self.config.gpu_layers == 0:
                    raise
                # GPU offload failed (e.g. no GPU available at runtime) - fall back to CPU.
                self._model = self._build(model, 0)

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

        with DEFAULT_METRICS.time("inference"):
            response = self._model(
                prompt,
                max_tokens=config.max_tokens,
                temperature=config.temperature,
                top_p=config.top_p,
                stop=list(config.stop),
                repeat_penalty=config.repeat_penalty,
                stream=False,
            )

        choice = response["choices"][0]
        usage = response.get("usage", {})

        if usage.get("prompt_tokens") is not None:
            DEFAULT_METRICS.incr("prompt_tokens", usage["prompt_tokens"])
        if usage.get("completion_tokens") is not None:
            DEFAULT_METRICS.incr("generated_tokens", usage["completion_tokens"])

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
            stop=list(config.stop),
            repeat_penalty=config.repeat_penalty,
            stream=True,
        )

        with DEFAULT_METRICS.time("inference"):
            for chunk in response:
                text = chunk["choices"][0]["text"]

                if text:
                    DEFAULT_METRICS.incr("generated_tokens")
                    yield text

    def chat(
        self,
        messages: list[dict],
        config: GenerationConfig,
    ) -> ModelResponse:
        if self._model is None:
            raise RuntimeError("No model loaded")

        if not messages:
            raise ValueError("Messages cannot be empty")

        with DEFAULT_METRICS.time("inference"):
            response = self._model.create_chat_completion(
                messages=messages,
                max_tokens=config.max_tokens,
                temperature=config.temperature,
                top_p=config.top_p,
                stop=list(config.stop),
                repeat_penalty=config.repeat_penalty,
                stream=False,
            )

        choice = response["choices"][0]
        usage = response.get("usage", {})

        if usage.get("prompt_tokens") is not None:
            DEFAULT_METRICS.incr("prompt_tokens", usage["prompt_tokens"])
        if usage.get("completion_tokens") is not None:
            DEFAULT_METRICS.incr("generated_tokens", usage["completion_tokens"])

        text = choice["message"].get("content") or ""

        return ModelResponse(
            text=text.strip(),
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            finish_reason=choice.get("finish_reason"),
        )

    def stream_chat(
        self,
        messages: list[dict],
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
            stop=list(config.stop),
            repeat_penalty=config.repeat_penalty,
            stream=True,
        )

        with DEFAULT_METRICS.time("inference"):
            for chunk in response:
                delta = chunk["choices"][0].get("delta", {})
                text = delta.get("content")

                if text:
                    DEFAULT_METRICS.incr("generated_tokens")
                    yield text