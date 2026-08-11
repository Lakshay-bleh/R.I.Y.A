from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class ModelStatus(str, Enum):
    AVAILABLE = "available"
    LOADING = "loading"
    LOADED = "loaded"
    UNLOADING = "unloading"


@dataclass
class Model:
    name: str
    path: str
    backend: str

    context_length: int = 2048
    format: str = "GGUF"
    status: ModelStatus = ModelStatus.AVAILABLE

    @property
    def file(self) -> Path:
        return Path(self.path)

    @property
    def exists(self) -> bool:
        return self.file.exists()

    @property
    def size(self) -> int:
        if not self.exists:
            return 0

        return self.file.stat().st_size