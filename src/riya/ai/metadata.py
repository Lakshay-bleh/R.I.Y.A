from dataclasses import dataclass
from pathlib import Path

from .model import Model


@dataclass(frozen=True)
class ModelMetadata:
    name: str
    path: str
    format: str
    backend: str
    size: int
    context_length: int
    exists: bool


def get_metadata(model: Model) -> ModelMetadata:
    path = Path(model.path)

    return ModelMetadata(
        name=model.name,
        path=str(path),
        format=model.format,
        backend=model.backend,
        size=path.stat().st_size if path.exists() else 0,
        context_length=model.context_length,
        exists=path.exists(),
    )