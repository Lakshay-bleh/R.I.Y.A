import pytest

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
