import pytest

from riya.ai.generation import GenerationConfig

import riya.ai.backends.llama_cpp as llama_cpp_module
from riya.ai.backends.llama_cpp import LlamaCppBackend
from riya.ai.metrics import DEFAULT_METRICS
from riya.ai.model import Model
from riya.ai.model_config import ModelConfig


def test_backend_starts_unloaded():
    backend = LlamaCppBackend()

    assert backend.is_loaded() is False


def test_backend_unload():
    backend = LlamaCppBackend()

    backend.unload()

    assert backend.is_loaded() is False


def test_backend_falls_back_to_cpu_when_gpu_load_fails(monkeypatch):
    calls = []

    class FakeLlama:
        def __init__(self, **kwargs):
            calls.append(kwargs["n_gpu_layers"])
            if kwargs["n_gpu_layers"] != 0:
                raise RuntimeError("GPU unavailable")

    monkeypatch.setattr(llama_cpp_module, "Llama", FakeLlama)

    backend = LlamaCppBackend(ModelConfig(gpu_layers=-1))
    backend.load(Model(name="qwen", path="models/qwen.gguf", backend="llama.cpp"))

    assert backend.is_loaded() is True
    assert calls == [-1, 0]


def test_backend_cpu_only_load_failure_propagates(monkeypatch):
    class FakeLlama:
        def __init__(self, **kwargs):
            raise RuntimeError("bad model file")

    monkeypatch.setattr(llama_cpp_module, "Llama", FakeLlama)

    backend = LlamaCppBackend(ModelConfig(gpu_layers=0))

    with pytest.raises(RuntimeError):
        backend.load(Model(name="qwen", path="models/qwen.gguf", backend="llama.cpp"))


def test_backend_load_records_model_load_time(monkeypatch):
    class FakeLlama:
        def __init__(self, **kwargs):
            pass

    monkeypatch.setattr(llama_cpp_module, "Llama", FakeLlama)

    before = len(DEFAULT_METRICS.get_timings("model_load"))

    backend = LlamaCppBackend()
    backend.load(Model(name="qwen", path="models/qwen.gguf", backend="llama.cpp"))

    assert len(DEFAULT_METRICS.get_timings("model_load")) == before + 1


def test_chat_uses_create_chat_completion(monkeypatch):
    calls = []

    class FakeLlama:
        def __init__(self, **kwargs):
            pass

        def create_chat_completion(self, **kwargs):
            calls.append(kwargs)

            return {
                "choices": [
                    {
                        "message": {"content": "Hi there."},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 5, "completion_tokens": 3},
            }

    monkeypatch.setattr(llama_cpp_module, "Llama", FakeLlama)

    backend = LlamaCppBackend()
    backend.load(Model(name="qwen", path="models/qwen.gguf", backend="llama.cpp"))

    messages = [{"role": "user", "content": "Hello"}]

    response = backend.chat(messages, GenerationConfig(repeat_penalty=1.2))

    assert response.text == "Hi there."
    assert response.finish_reason == "stop"
    assert response.prompt_tokens == 5
    assert response.completion_tokens == 3

    assert calls[0]["messages"] == messages
    assert calls[0]["repeat_penalty"] == 1.2


def test_stream_chat_yields_deltas(monkeypatch):
    class FakeLlama:
        def __init__(self, **kwargs):
            pass

        def create_chat_completion(self, **kwargs):
            assert kwargs["stream"] is True

            return iter(
                [
                    {"choices": [{"delta": {"content": "Hi"}}]},
                    {"choices": [{"delta": {}}]},
                    {"choices": [{"delta": {"content": " there."}}]},
                ]
            )

    monkeypatch.setattr(llama_cpp_module, "Llama", FakeLlama)

    backend = LlamaCppBackend()
    backend.load(Model(name="qwen", path="models/qwen.gguf", backend="llama.cpp"))

    chunks = list(
        backend.stream_chat(
            [{"role": "user", "content": "Hello"}],
            GenerationConfig(),
        )
    )

    assert chunks == ["Hi", " there."]


def test_chat_requires_loaded_model():
    backend = LlamaCppBackend()

    with pytest.raises(RuntimeError):
        backend.chat([{"role": "user", "content": "Hi"}], GenerationConfig())


def test_chat_rejects_empty_messages(monkeypatch):
    class FakeLlama:
        def __init__(self, **kwargs):
            pass

    monkeypatch.setattr(llama_cpp_module, "Llama", FakeLlama)

    backend = LlamaCppBackend()
    backend.load(Model(name="qwen", path="models/qwen.gguf", backend="llama.cpp"))

    with pytest.raises(ValueError):
        backend.chat([], GenerationConfig())
