from dataclasses import dataclass, field
from enum import Enum

from .config import ModelConfig


class ModelStatus(Enum):
    AVAILABLE = "available"
    LOADING = "loading"
    LOADED = "loaded"
    UNLOADING = "unloading"


@dataclass
class Model:
    name: str
    path: str
    backend: str
    format: str = "GGUF"
    context_length: int = 4096
    capabilities: list[str] = field(default_factory=list)
    config: ModelConfig = field(default_factory=ModelConfig)

    status: ModelStatus = ModelStatus.AVAILABLE