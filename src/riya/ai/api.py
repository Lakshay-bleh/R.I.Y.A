from __future__ import annotations

from pathlib import Path
from typing import Optional

from .cache import ModelCache
from .chat import ChatService
from .config import ModelConfig
from .hardware import has_gpu
from .manager import ModelManager
from .model_config import ModelConfig as BackendConfig
from .model_service import ModelService
from .registry import ModelRegistry
from .storage import ModelStorage
from .tool_service import ToolService
from .memory_integration import MemoryIntegration
from .backends.llama_cpp import LlamaCppBackend
from riya.ai.router import ToolRouter
from riya.tools.api import ToolAPI
from riya.tools.builtin import (
    create_application_tools,
    create_process_tools,
    create_system_info_tools,
)
from riya.tools.registry import ToolRegistry
from riya.tools.safety import SafetyPolicy

_MODEL_ROOT: Path | None = None
_REGISTRY: Optional[ModelRegistry] = None
_CACHE: Optional[ModelCache] = None
_STORAGE: Optional[ModelStorage] = None
_SERVICE: Optional[ModelService] = None
_BACKEND: Optional[LlamaCppBackend] = None
_MANAGER: Optional[ModelManager] = None
_MEMORY: Optional[MemoryIntegration] = None
_TOOL_SERVICE: Optional[ToolService] = None
_CHAT: Optional[ChatService] = None


def get_model_root() -> Path:
    global _MODEL_ROOT

    if _MODEL_ROOT is None:
        _MODEL_ROOT = Path.cwd() / "models"

    return _MODEL_ROOT


def set_model_root(path: str | Path) -> None:
    global _MODEL_ROOT

    _MODEL_ROOT = Path(path)


def get_registry() -> ModelRegistry:
    global _REGISTRY

    if _REGISTRY is None:
        _REGISTRY = ModelRegistry()

    return _REGISTRY


def get_cache() -> ModelCache:
    global _CACHE

    if _CACHE is None:
        _CACHE = ModelCache(get_model_root() / "cache")

    return _CACHE


def get_storage() -> ModelStorage:
    global _STORAGE

    if _STORAGE is None:
        _STORAGE = ModelStorage(get_model_root() / "storage")

    return _STORAGE


def get_model_service() -> ModelService:
    global _SERVICE

    if _SERVICE is None:
        _SERVICE = ModelService(
            get_registry(),
            get_cache(),
            get_storage(),
        )

    return _SERVICE


def get_backend() -> LlamaCppBackend:
    global _BACKEND

    if _BACKEND is None:
        gpu_layers = -1 if has_gpu() else 0
        _BACKEND = LlamaCppBackend(BackendConfig(gpu_layers=gpu_layers))

    return _BACKEND


def get_manager() -> ModelManager:
    global _MANAGER

    if _MANAGER is None:
        _MANAGER = ModelManager(
            get_registry(),
            get_backend(),
        )

    return _MANAGER


def get_tool_service() -> ToolService:
    global _TOOL_SERVICE

    if _TOOL_SERVICE is None:
        registry = ToolRegistry()

        for tool in create_application_tools():
            registry.register(tool)

        # process.kill is deliberately not registered directly: the
        # model only ever reaches process control through app.close,
        # which resolves a friendly name server-side rather than
        # exposing a raw PID as something to guess at.
        for tool in create_process_tools():
            if tool.name != "process.kill":
                registry.register(tool)

        for tool in create_system_info_tools():
            registry.register(tool)

        api = ToolAPI(registry=registry, safety=SafetyPolicy())

        _TOOL_SERVICE = ToolService(api=api)

    return _TOOL_SERVICE


def get_memory_integration() -> MemoryIntegration:
    global _MEMORY

    if _MEMORY is None:
        _MEMORY = MemoryIntegration()

    return _MEMORY


def get_chat_service() -> ChatService:
    global _CHAT

    if _CHAT is not None:
        return _CHAT

    manager = get_manager()
    registry = get_registry()
    storage = get_storage()

    for model in storage.list_models():
        if not registry.exists(model.name):
            registry.register(model)

    if manager.active_model is None:
        models = storage.list_models()

        if models:
            manager.load(models[0].name)

    router = ToolRouter(manager.backend)

    _CHAT = ChatService(
        manager,
        memory=get_memory_integration(),
        tools=get_tool_service(),
        settings=ModelConfig(),
        router=router,
    )

    return _CHAT


def reset_state() -> None:
    global _MODEL_ROOT, _REGISTRY, _CACHE, _STORAGE, _SERVICE
    global _BACKEND, _MANAGER, _MEMORY, _TOOL_SERVICE, _CHAT

    _MODEL_ROOT = None
    _REGISTRY = None
    _CACHE = None
    _STORAGE = None
    _SERVICE = None
    _BACKEND = None
    _MANAGER = None
    _MEMORY = None
    _TOOL_SERVICE = None
    _CHAT = None
