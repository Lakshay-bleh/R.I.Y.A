from pathlib import Path

import pytest

from riya.ai import Model, ModelManager, ModelRegistry
from riya.ai.backends import LlamaCppBackend
from riya.ai.response import ModelResponse


MODEL_PATH = Path("models/storage/qwen2.5-0.5b-instruct-q4_k_m.gguf")

@pytest.mark.skipif(
    not MODEL_PATH.exists(),
    reason="Real GGUF model not available",
)
def test_real_local_inference():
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

    response = manager.generate(
        "Say hello in one short sentence."
    )

    assert isinstance(response, ModelResponse)
    assert response.text.strip()
    assert response.prompt_tokens is not None
    assert response.completion_tokens is not None
    assert response.finish_reason is not None

    manager.unload()