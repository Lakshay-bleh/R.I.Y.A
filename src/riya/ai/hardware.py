from dataclasses import dataclass
import os
import platform


@dataclass(frozen=True)
class HardwareInfo:
    system: str
    cpu_count: int
    gpu_available: bool


def detect_hardware() -> HardwareInfo:
    gpu_available = False

    try:
        import torch

        gpu_available = torch.cuda.is_available()
    except ImportError:
        pass

    return HardwareInfo(
        system=platform.system(),
        cpu_count=os.cpu_count() or 1,
        gpu_available=gpu_available,
    )