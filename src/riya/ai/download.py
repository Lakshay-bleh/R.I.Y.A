from __future__ import annotations

from pathlib import Path
from urllib.request import urlretrieve
from urllib.error import URLError
from typing import Callable


def download_url(url: str, dest: Path, progress: Callable[[int, int], None] | None = None) -> Path:
    """Download a file from `url` to `dest`.

    `dest` may be a directory or full file path. Returns the Path to the downloaded file.
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)

    try:
        # urlretrieve returns (filename, headers)
        filename, _ = urlretrieve(url, filename=str(dest))
        return Path(filename)
    except URLError as exc:
        raise RuntimeError(f"Failed to download {url}: {exc}") from exc


__all__ = ["download_url"]
from abc import ABC, abstractmethod
from pathlib import Path


class ModelDownloader(ABC):
    @abstractmethod
    def download(
        self,
        source: str,
        destination: Path,
    ) -> Path:
        raise NotImplementedError