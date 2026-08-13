from pathlib import Path

from riya.ai.storage import ModelStorage


def test_store_and_list(tmp_path):
    storage = ModelStorage(tmp_path)

    src = tmp_path / "qwen.gguf"
    src.write_text("dummy")

    model = storage.store_from_path(src)

    assert model.name == "qwen"
    assert storage.get("qwen") is not None


def test_metadata_and_remove(tmp_path):
    storage = ModelStorage(tmp_path)

    src = tmp_path / "llama.gguf"
    src.write_text("data")

    model = storage.store_from_path(src, name="llama")

    meta = storage.metadata("llama")
    assert meta.get("name") == "llama"

    storage.remove("llama")

    assert storage.get("llama") is None
from pathlib import Path

import pytest

from riya.ai.storage import ModelStorage


def test_storage_creates_directory(tmp_path):
    root = tmp_path / "models"

    storage = ModelStorage(root)

    assert root.exists()
    assert root.is_dir()


def test_path_for(tmp_path):
    storage = ModelStorage(tmp_path)

    assert storage.path_for("qwen") == tmp_path / "qwen.gguf"


def test_path_for_existing_extension(tmp_path):
    storage = ModelStorage(tmp_path)

    assert storage.path_for("qwen.gguf") == tmp_path / "qwen.gguf"


def test_register(tmp_path):
    storage = ModelStorage(tmp_path)

    model = storage.register("qwen")

    assert model.name == "qwen"
    assert model.backend == "llama.cpp"
    assert model.path == str(tmp_path / "qwen.gguf")


def test_list_models(tmp_path):
    storage = ModelStorage(tmp_path)

    (tmp_path / "qwen.gguf").touch()
    (tmp_path / "llama.gguf").touch()
    (tmp_path / "notes.txt").touch()

    models = storage.list()

    assert len(models) == 2
    assert all(path.suffix == ".gguf" for path in models)


def test_remove(tmp_path):
    storage = ModelStorage(tmp_path)

    path = tmp_path / "qwen.gguf"
    path.touch()

    storage.remove("qwen")

    assert not path.exists()


def test_remove_missing_model(tmp_path):
    storage = ModelStorage(tmp_path)

    with pytest.raises(FileNotFoundError):
        storage.remove("qwen")

# ============================================================
# store_from_url
#
# The on-disk filename must be built from `name`, not the URL: every
# lookup (list_models/get/remove) discovers models by filename via
# ModelDiscovery, which never consults the metadata dict. Saving under
# the URL's raw filename while only recording `name` in metadata made
# a caller-supplied name silently unusable for get()/remove().
# ============================================================


def test_store_from_url_uses_the_given_name_for_the_file(tmp_path, monkeypatch):
    import riya.ai.storage as storage_module

    def fake_download(url, dest):
        Path(dest).write_bytes(b"fake gguf bytes")
        return Path(dest)

    monkeypatch.setattr(storage_module, "download_url", fake_download)

    storage = ModelStorage(tmp_path)

    model = storage.store_from_url(
        "https://example.com/some-repo/actual-file-name.gguf",
        name="my-model",
    )

    assert model.name == "my-model"
    assert (tmp_path / "my-model.gguf").exists()
    assert not (tmp_path / "actual-file-name.gguf").exists()


def test_store_from_url_result_is_discoverable_by_name(tmp_path, monkeypatch):
    import riya.ai.storage as storage_module

    def fake_download(url, dest):
        Path(dest).write_bytes(b"fake gguf bytes")
        return Path(dest)

    monkeypatch.setattr(storage_module, "download_url", fake_download)

    storage = ModelStorage(tmp_path)

    storage.store_from_url(
        "https://example.com/some-repo/actual-file-name.gguf",
        name="my-model",
    )

    assert storage.get("my-model") is not None
    assert any(model.name == "my-model" for model in storage.list_models())


def test_store_from_url_result_is_removable_by_name(tmp_path, monkeypatch):
    import riya.ai.storage as storage_module

    def fake_download(url, dest):
        Path(dest).write_bytes(b"fake gguf bytes")
        return Path(dest)

    monkeypatch.setattr(storage_module, "download_url", fake_download)

    storage = ModelStorage(tmp_path)

    storage.store_from_url(
        "https://example.com/some-repo/actual-file-name.gguf",
        name="my-model",
    )

    storage.remove("my-model")

    assert storage.get("my-model") is None
    assert not (tmp_path / "my-model.gguf").exists()


def test_store_from_url_without_a_name_falls_back_to_the_url_filename(
    tmp_path, monkeypatch
):
    import riya.ai.storage as storage_module

    def fake_download(url, dest):
        Path(dest).write_bytes(b"fake gguf bytes")
        return Path(dest)

    monkeypatch.setattr(storage_module, "download_url", fake_download)

    storage = ModelStorage(tmp_path)

    model = storage.store_from_url(
        "https://example.com/some-repo/actual-file-name.gguf"
    )

    assert model.name == "actual-file-name"
    assert (tmp_path / "actual-file-name.gguf").exists()
    assert storage.get("actual-file-name") is not None
