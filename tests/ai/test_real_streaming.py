from pathlib import Path

import pytest

from riya.ai.backends.llama_cpp import LlamaCppBackend
from riya.ai.generation import GenerationConfig
from riya.ai.manager import ModelManager
from riya.ai.model import Model
from riya.ai.registry import ModelRegistry


MODEL_PATH = Path(
    "models/storage/qwen2.5-0.5b-instruct-q4_k_m.gguf"
)


@pytest.mark.skipif(
    not MODEL_PATH.exists(),
    reason="Real GGUF model not available",
)
def test_real_streaming():
    registry = ModelRegistry()

    model = Model(
        name="qwen",
        path=str(MODEL_PATH),
        backend="llama.cpp",
        context_length=2048,
    )

    registry.register(model)

    backend = LlamaCppBackend()
    manager = ModelManager(registry, backend)

    manager.load("qwen")

    chunks = list(
        manager.stream(
            "Say hello in one short sentence.",
            GenerationConfig(
                max_tokens=50,
            ),
        )
    )

    assert chunks
    assert all(isinstance(chunk, str) for chunk in chunks)

    text = "".join(chunks)

    assert text.strip()

    manager.unload()