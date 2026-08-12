from __future__ import annotations

import os
import time
from typing import Optional, Dict

try:
    import psutil
except Exception:  # pragma: no cover - optional dependency
    psutil = None

from .hardware import detect_gpus


def cpu_percent(interval: float = 0.1) -> float:
    if psutil:
        return psutil.cpu_percent(interval=interval)
    # fallback
    try:
        load = os.getloadavg()
        # normalize to percent of cores
        cores = os.cpu_count() or 1
        return (load[0] / cores) * 100.0
    except Exception:
        return 0.0


def memory_usage() -> Dict[str, float]:
    if psutil:
        mem = psutil.virtual_memory()
        return {"total": mem.total / (1024 ** 2), "used": mem.used / (1024 ** 2), "percent": mem.percent}

    # fallback using /proc on Unix
    try:
        with open("/proc/meminfo") as f:
            info = f.read()
        lines = {k: int(v.split()[0]) for k, v in (line.split(":") for line in info.splitlines() if ":" in line)}
        total_kb = lines.get("MemTotal", 0)
        free_kb = lines.get("MemFree", 0) + lines.get("Buffers", 0) + lines.get("Cached", 0)
        used_kb = total_kb - free_kb
        total = total_kb / 1024.0
        used = used_kb / 1024.0
        percent = (used_kb / total_kb * 100.0) if total_kb else 0.0
        return {"total": total, "used": used, "percent": percent}
    except Exception:
        return {"total": 0.0, "used": 0.0, "percent": 0.0}


def gpu_utilization() -> Optional[Dict]:
    gpus = detect_gpus()
    if not gpus:
        return None

    # return aggregated info
    return {"count": len(gpus), "gpus": gpus}


__all__ = ["cpu_percent", "memory_usage", "gpu_utilization"]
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