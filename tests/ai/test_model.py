from riya.ai.config import ModelConfig
from riya.ai.model import Model, ModelStatus


def test_model_creation():
    model = Model(
        name="qwen",
        path="models/qwen.gguf",
        backend="llama.cpp",
    )

    assert model.name == "qwen"
    assert model.path == "models/qwen.gguf"
    assert model.backend == "llama.cpp"
    assert model.format == "GGUF"
    assert model.status == ModelStatus.AVAILABLE


def test_model_config_defaults():
    config = ModelConfig()

    assert config.temperature == 0.7
    assert config.max_tokens == 512
    assert config.context_length == 4096
    assert config.top_p == 0.9
    assert config.streaming is True