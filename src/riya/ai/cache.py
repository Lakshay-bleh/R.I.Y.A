from pathlib import Path


class ModelCache:
    def __init__(self, directory: str | Path):
        self.directory = Path(directory).expanduser()

    def ensure(self) -> Path:
        self.directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        return self.directory

    def contains(self, name: str) -> bool:
        return (self.directory / name).exists()

    def get(self, name: str) -> Path:
        path = self.directory / name

        if not path.exists():
            raise FileNotFoundError(name)

        return path

    def remove(self, name: str) -> None:
        path = self.get(name)

        if not path.is_file():
            raise IsADirectoryError(name)

        path.unlink()