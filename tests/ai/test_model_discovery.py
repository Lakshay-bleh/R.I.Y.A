from pathlib import Path

from riya.ai.model import Model


def test_model_path_exists(tmp_path):
    model_path = tmp_path / "qwen.gguf"
    model_path.touch()

    model = Model(
        name="qwen",
        path=str(model_path),
        backend="llama.cpp",
        context_length=2048,
    )

    assert Path(model.path).exists()


def test_model_path_string():
    model = Model(
        name="qwen",
        path="models/qwen.gguf",
        backend="llama.cpp",
        context_length=2048,
    )

    assert isinstance(model.path, str)