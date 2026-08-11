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