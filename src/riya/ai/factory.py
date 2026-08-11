from pathlib import Path

from .backends.llama_cpp import LlamaCppBackend
from .chat import ChatService
from .manager import ModelManager
from .model import Model
from .registry import ModelRegistry


MODEL_PATH = Path(
    "models/qwen2.5-0.5b-instruct-q4_k_m.gguf"
)


def create_chat_service() -> ChatService:
    if not MODEL_PATH.exists():
        raise FileNotFoundError(
            f"Model file not found: {MODEL_PATH}"
        )

    registry = ModelRegistry()

    registry.register(
        Model(
            name="qwen",
            path=str(MODEL_PATH),
            backend="llama.cpp",
            context_length=2048,
        )
    )

    backend = LlamaCppBackend()

    manager = ModelManager(
        registry,
        backend,
    )

    manager.load("qwen")

    return ChatService(manager)