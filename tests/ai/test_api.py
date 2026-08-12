from riya.ai import api
from riya.ai.api import reset_state, set_model_root


def test_get_backend_uses_cpu_when_no_gpu(tmp_path, monkeypatch):
    reset_state()
    set_model_root(tmp_path)
    monkeypatch.setattr(api, "has_gpu", lambda: False)

    backend = api.get_backend()

    assert backend.config.gpu_layers == 0


def test_get_backend_offloads_all_layers_when_gpu_present(tmp_path, monkeypatch):
    reset_state()
    set_model_root(tmp_path)
    monkeypatch.setattr(api, "has_gpu", lambda: True)

    backend = api.get_backend()

    assert backend.config.gpu_layers == -1


def test_get_chat_service_wires_memory_tools_and_settings(tmp_path):
    reset_state()
    set_model_root(tmp_path)

    chat = api.get_chat_service()

    assert chat.memory is api.get_memory_integration()
    assert chat.tools is api.get_tool_service()
    assert chat.settings is not None
