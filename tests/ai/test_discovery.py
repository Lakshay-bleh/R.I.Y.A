from riya.ai.discovery import ModelDiscovery


def test_discover_models(tmp_path):
    (tmp_path / "qwen.gguf").touch()
    (tmp_path / "llama.gguf").touch()
    (tmp_path / "readme.txt").touch()

    discovery = ModelDiscovery([tmp_path])

    models = discovery.discover()

    assert len(models) == 2
    assert models[0].name == "llama"
    assert models[1].name == "qwen"


def test_find_model(tmp_path):
    (tmp_path / "qwen.gguf").touch()

    discovery = ModelDiscovery([tmp_path])

    model = discovery.find("qwen")

    assert model is not None
    assert model.name == "qwen"


def test_find_missing_model(tmp_path):
    discovery = ModelDiscovery([tmp_path])

    assert discovery.find("qwen") is None


def test_missing_directory(tmp_path):
    discovery = ModelDiscovery(
        [tmp_path / "does-not-exist"]
    )

    assert discovery.discover() == []