from pathlib import Path

from .model import Model


class ModelStorage:
    def __init__(self, root: str | Path = "models"):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def path_for(self, name: str, extension: str = ".gguf") -> Path:
        if not name.strip():
            raise ValueError("Model name cannot be empty")

        filename = name

        if not filename.endswith(extension):
            filename += extension

        return self.root / filename

    def exists(self, name: str) -> bool:
        return self.path_for(name).exists()

    def list(self) -> list[Path]:
        return sorted(self.root.glob("*.gguf"))

    def remove(self, name: str) -> None:
        path = self.path_for(name)

        if not path.exists():
            raise FileNotFoundError(
                f"Model not found: {name}"
            )

        path.unlink()

    def register(
        self,
        name: str,
        backend: str = "llama.cpp",
        context_length: int = 2048,
    ) -> Model:
        path = self.path_for(name)

        return Model(
            name=Path(name).stem,
            path=str(path),
            backend=backend,
            context_length=context_length,
        )