from riya.ai.backends.llama_cpp import LlamaCppBackend


def test_backend_starts_unloaded():
    backend = LlamaCppBackend()

    assert backend.is_loaded() is False


def test_backend_unload():
    backend = LlamaCppBackend()

    backend.unload()

    assert backend.is_loaded() is False
    