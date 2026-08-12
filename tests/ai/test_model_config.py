import pytest

from riya.ai.model_config import ModelConfig


def test_model_config_defaults():
    config = ModelConfig()

    assert config.context_length == 2048
    assert config.gpu_layers == 0
    assert config.threads is None
    assert config.batch_size == 512


def test_model_config_allows_all_layers_on_gpu():
    config = ModelConfig(gpu_layers=-1)

    assert config.gpu_layers == -1


def test_model_config_rejects_invalid_gpu_layers():
    with pytest.raises(ValueError):
        ModelConfig(gpu_layers=-2)


def test_model_config_rejects_invalid_context_length():
    with pytest.raises(ValueError):
        ModelConfig(context_length=0)


def test_model_config_rejects_invalid_batch_size():
    with pytest.raises(ValueError):
        ModelConfig(batch_size=0)


def test_model_config_rejects_invalid_threads():
    with pytest.raises(ValueError):
        ModelConfig(threads=0)
