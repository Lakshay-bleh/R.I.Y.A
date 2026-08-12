from riya.commands.model import model_command
from riya.ai.api import reset_state, set_model_root
from riya.ai.storage import ModelStorage


def test_model_command_list_and_search(tmp_path, capsys):
    reset_state()
    set_model_root(tmp_path)

    storage = ModelStorage(tmp_path / "storage")
    src = tmp_path / "source.gguf"
    src.write_bytes(b"data")
    storage.store_from_path(src, name="qwen")

    model_command(["list"])
    out = capsys.readouterr().out
    assert "qwen" in out

    model_command(["search", "qwe"])
    out = capsys.readouterr().out
    assert "qwen" in out


def test_model_command_info_for_existing_model(tmp_path, capsys):
    reset_state()
    set_model_root(tmp_path)

    storage = ModelStorage(tmp_path / "storage")
    src = tmp_path / "source.gguf"
    src.write_bytes(b"data")
    storage.store_from_path(src, name="qwen")

    model_command(["info", "qwen"])
    out = capsys.readouterr().out
    assert "Name: qwen" in out
    assert "Backend:" in out


def test_model_command_remove_unknown(tmp_path, capsys):
    reset_state()
    set_model_root(tmp_path)

    model_command(["remove", "missing"])
    out = capsys.readouterr().out
    assert "Could not remove model" in out
