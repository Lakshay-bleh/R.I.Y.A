from riya.ai.metadata import get_metadata
from riya.ai.model import Model


def test_metadata(tmp_path):
    path = tmp_path / "qwen.gguf"
    path.write_bytes(b"12345")

    model = Model(
        name="qwen",
        path=str(path),
        backend="llama.cpp",
        context_length=4096,
    )

    metadata = get_metadata(model)

    assert metadata.name == "qwen"
    assert metadata.format == "GGUF"
    assert metadata.backend == "llama.cpp"
    assert metadata.size == 5
    assert metadata.context_length == 4096
    assert metadata.exists is True


def test_metadata_missing_model(tmp_path):
    path = tmp_path / "missing.gguf"

    model = Model(
        name="qwen",
        path=str(path),
        backend="llama.cpp",
    )

    metadata = get_metadata(model)

    assert metadata.exists is False
    assert metadata.size == 0