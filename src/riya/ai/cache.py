from pathlib import Path


class ModelCache:
    def __init__(self, directory: str | Path, extension: str = ".gguf"):
        self.directory = Path(directory).expanduser()
        self.extension = extension

    def ensure(self) -> Path:
        self.directory.mkdir(parents=True, exist_ok=True)
        return self.directory

    def path_for(self, name: str) -> Path:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Model name cannot be empty")

        filename = name
        if not filename.endswith(self.extension):
            filename += self.extension

        return self.directory / filename

    def contains(self, name: str) -> bool:
        return self.path_for(name).exists()

    def get(self, name: str) -> Path:
        path = self.path_for(name)

        if not path.exists():
            raise FileNotFoundError(name)

        return path

    def put(self, name: str, source: str | Path) -> Path:
        source_path = Path(source)

        if not source_path.exists():
            raise FileNotFoundError(source)

        self.ensure()
        dest = self.path_for(name)
        dest.write_bytes(source_path.read_bytes())

        return dest

    def remove(self, name: str) -> None:
        path = self.get(name)

        if not path.is_file():
            raise IsADirectoryError(name)

        path.unlink()