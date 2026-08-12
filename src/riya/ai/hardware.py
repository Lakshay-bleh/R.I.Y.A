from __future__ import annotations

import shutil
import subprocess
from typing import List, Dict


def _query_nvidia_smi() -> List[Dict]:
    try:
        out = subprocess.check_output([
            "nvidia-smi",
            "--query-gpu=name,memory.total,utilization.gpu",
            "--format=csv,noheader,nounits",
        ], stderr=subprocess.DEVNULL, text=True)
    except Exception:
        return []

    gpus = []
    for line in out.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 3:
            name, memory, util = parts[:3]
            try:
                memory = int(memory)
                util = int(util)
            except Exception:
                memory = 0
                util = 0

            gpus.append({"name": name, "memory_mb": memory, "util_percent": util})

    return gpus


def detect_gpus() -> List[Dict]:
    """Return a list of GPU descriptions. Non-fatal if no GPUs or tools present."""
    # Prefer torch if available
    try:
        import torch

        if torch.cuda.is_available():
            gpus = []
            for i in range(torch.cuda.device_count()):
                prop = torch.cuda.get_device_properties(i)
                name = prop.name if hasattr(prop, "name") else f"cuda:{i}"
                total = getattr(prop, "total_memory", 0) // (1024 * 1024)
                gpus.append({"name": name, "memory_mb": int(total), "util_percent": 0})

            return gpus
    except Exception:
        pass

    # Fall back to nvidia-smi if present
    if shutil.which("nvidia-smi"):
        return _query_nvidia_smi()

    return []


def has_gpu() -> bool:
    return len(detect_gpus()) > 0


__all__ = ["detect_gpus", "has_gpu"]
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