from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Optional

from .model import Model
from .discovery import ModelDiscovery
from .download import download_url


class ModelStorage:
    def __init__(self, storage_dir: Path | str):
        self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self._meta_file = self.storage_dir / "metadata.json"
        self._metadata: Dict[str, Dict] = {}
        self._load_metadata()

    def _load_metadata(self) -> None:
        if self._meta_file.exists():
            try:
                with self._meta_file.open("r", encoding="utf8") as f:
                    self._metadata = json.load(f)
            except Exception:
                self._metadata = {}

    def _save_metadata(self) -> None:
        with self._meta_file.open("w", encoding="utf8") as f:
            json.dump(self._metadata, f, indent=2)

    def store_from_path(self, src: Path | str, name: Optional[str] = None) -> Model:
        src = Path(src)
        if name is None:
            name = src.stem

        dest = self.storage_dir / f"{name}{src.suffix}"
        dest.write_bytes(src.read_bytes())

        meta = {
            "name": name,
            "path": str(dest),
            "size": dest.stat().st_size,
        }
        self._metadata[name] = meta
        self._save_metadata()

        return Model(name=name, path=str(dest), backend="llama.cpp")

    def store_from_url(self, url: str, name: Optional[str] = None) -> Model:
        # choose file name from url if not provided
        filename = Path(url.split("/")[-1])
        if name is None:
            name = filename.stem

        # The file on disk must be named after `name`, not the URL: every
        # lookup (list_models/get/remove) discovers models by filename via
        # ModelDiscovery, which knows nothing about self._metadata. Saving
        # under the URL's filename while only recording `name` in metadata
        # made a caller-supplied name silently unusable for get()/remove().
        dest = self.storage_dir / f"{name}{filename.suffix}"
        download_url(url, dest)

        meta = {
            "name": name,
            "path": str(dest),
            "size": dest.stat().st_size,
            "source": url,
        }
        self._metadata[name] = meta
        self._save_metadata()

        return Model(name=name, path=str(dest), backend="llama.cpp")

    def list(self) -> list[Model]:
        # Backwards-compatible API: return file Paths for existing callers/tests
        return sorted(self.storage_dir.glob("*.gguf"))

    def list_models(self) -> list[Model]:
        discovery = ModelDiscovery([self.storage_dir])
        return discovery.discover()

    def get(self, name: str) -> Optional[Model]:
        for m in self.list_models():
            if m.name == name:
                return m
        return None

    def remove(self, name: str) -> None:
        # Support both metadata-managed models and files that exist in the directory
        meta = self._metadata.get(name)
        path = None

        if meta:
            path = Path(meta.get("path"))
        else:
            # try legacy path-based removal
            candidate = self.path_for(name)
            if candidate.exists():
                path = candidate

        if path is None or not path.exists():
            raise FileNotFoundError(f"Model not found: {name}")

        path.unlink()

        if name in self._metadata:
            del self._metadata[name]
            self._save_metadata()

    # Backwards-compatible helpers
    def path_for(self, name: str, extension: str = ".gguf") -> Path:
        if not name.strip():
            raise ValueError("Model name cannot be empty")

        filename = name

        if not filename.endswith(extension):
            filename += extension

        return self.storage_dir / filename

    def exists(self, name: str) -> bool:
        return self.path_for(name).exists()

    def register(self, name: str, backend: str = "llama.cpp", context_length: int = 2048) -> Model:
        path = self.path_for(name)

        return Model(
            name=Path(name).stem,
            path=str(path),
            backend=backend,
            context_length=context_length,
        )

    def metadata(self, name: str) -> Dict:
        return self._metadata.get(name, {})


__all__ = ["ModelStorage"]

