"""What this machine can run."""

from __future__ import annotations

import platform
import shutil
import subprocess
from dataclasses import dataclass


@dataclass
class Machine:
    os: str
    cpu_count: int
    ram_gb: float
    vram_gb: float  # 0 when no usable GPU
    gpu_name: str = ""
    apple_silicon: bool = False
    disk_gb: float = 0.0  # free space for models; 0 = unknown
    profile: str = ""     # set when this is a named profile standing in for the real machine

    @property
    def tier(self) -> str:
        """low / mid / high: decides which models are sensible."""

        budget = self.vram_gb or (self.ram_gb * 0.6 if self.apple_silicon else 0)

        if budget >= 8 or self.ram_gb >= 24:
            return "high"

        if budget >= 3 or self.ram_gb >= 8:
            return "mid"

        return "low"

    def describe(self) -> str:
        gpu = f", GPU {self.gpu_name} {self.vram_gb:.0f} GB" if self.vram_gb else ", no GPU"

        shown = f" [profile: {self.profile}]" if self.profile else ""

        return f"{self.os}, {self.cpu_count} CPU threads, {self.ram_gb:.0f} GB RAM{gpu} (tier: {self.tier}){shown}"


def _nvidia(run=subprocess.run) -> tuple[float, str]:
    if not shutil.which("nvidia-smi"):
        return 0.0, ""

    try:
        out = run(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10,
        ).stdout.strip().splitlines()[0]
        name, mem = [part.strip() for part in out.rsplit(",", 1)]

        return float(mem) / 1024, name

    except Exception:
        return 0.0, ""


def detect_machine(system=None, ram_bytes=None, cpus=None, nvidia=_nvidia, machine=None) -> Machine:
    import os

    import psutil

    ram = ram_bytes if ram_bytes is not None else psutil.virtual_memory().total
    vram, gpu = nvidia()
    arch = machine or platform.machine()
    name = system or platform.system()

    try:
        from riya.paths import riya_home

        disk = shutil.disk_usage(riya_home()).free / 1024 ** 3

    except Exception:
        disk = 0.0

    return Machine(
        disk_gb=disk,
        os=name,
        cpu_count=cpus or os.cpu_count() or 1,
        ram_gb=ram / 1024 ** 3,
        vram_gb=vram,
        gpu_name=gpu,
        apple_silicon=name == "Darwin" and arch in ("arm64", "aarch64"),
    )
