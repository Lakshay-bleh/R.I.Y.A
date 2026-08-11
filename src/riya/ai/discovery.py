from pathlib import Path

from .model import Model


class ModelDiscovery:
    def __init__(self, directories: list[str | Path]):
        self.directories = [
            Path(directory)
            for directory in directories
        ]

    def discover(self) -> list[Model]:
        models: list[Model] = []

        for directory in self.directories:
            if not directory.exists():
                continue

            for path in sorted(directory.glob("*.gguf")):
                models.append(
                    Model(
                        name=path.stem,
                        path=str(path),
                        backend="llama.cpp",
                    )
                )

        return models

    def find(self, name: str) -> Model | None:
        for model in self.discover():
            if model.name == name:
                return model

        return None


def discover_models(
    directory: str | Path,
) -> list[Model]:
    """Discover GGUF models in a directory."""
    discovery = ModelDiscovery([directory])
    return discovery.discover()