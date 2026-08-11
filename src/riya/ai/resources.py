from dataclasses import dataclass
import os


@dataclass(frozen=True)
class ResourceSnapshot:
    cpu_count: int
    memory_available: int | None


def snapshot() -> ResourceSnapshot:
    memory_available = None

    try:
        import psutil

        memory_available = psutil.virtual_memory().available
    except ImportError:
        pass

    return ResourceSnapshot(
        cpu_count=os.cpu_count() or 1,
        memory_available=memory_available,
    )