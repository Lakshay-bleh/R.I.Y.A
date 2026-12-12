"""`riya phone --anywhere`: reach the phone app away from home. Off by default.

Order: Tailscale if it is installed and signed in (a private network, with a
real HTTPS name via `tailscale serve`), else a Cloudflare quick tunnel. The
cloudflared binary is downloaded from Cloudflare's official releases, only
after asking. Pairing is still required either way.
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import stat
import subprocess
import threading
import time

from riya.paths import riya_home

TRY_CLOUDFLARE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
BASE = "https://github.com/cloudflare/cloudflared/releases/latest/download/"


class TunnelError(RuntimeError):
    pass


def release_name(system: str | None = None, machine: str | None = None) -> str:
    system, machine = system or platform.system(), (machine or platform.machine()).lower()
    arch = "arm64" if machine in ("arm64", "aarch64") else "386" if machine in ("i386", "i686", "x86") else "amd64"

    if system == "Windows":
        return f"cloudflared-windows-{arch}.exe"

    if system == "Darwin":
        return f"cloudflared-darwin-{arch}.tgz"

    return f"cloudflared-linux-{arch}"


def find_cloudflared(which=shutil.which) -> str | None:
    found = which("cloudflared")

    if found:
        return found

    for name in ("cloudflared", "cloudflared.exe"):
        local = riya_home() / "bin" / name

        if local.exists():
            return str(local)

    return None


def download_cloudflared(fetch=None, system: str | None = None, machine: str | None = None) -> str:
    """Download the official binary into ~/.riya/bin. The caller has already asked."""

    name = release_name(system, machine)
    folder = riya_home() / "bin"
    folder.mkdir(exist_ok=True)
    target = folder / ("cloudflared.exe" if name.endswith(".exe") else "cloudflared")

    if fetch is None:
        import requests

        def fetch(url, dest):
            with requests.get(url, stream=True, timeout=(10, 120)) as response:
                response.raise_for_status()

                with open(dest, "wb") as handle:
                    for block in response.iter_content(1 << 20):
                        handle.write(block)

    from riya.local.policy import allow_network

    with allow_network():
        if name.endswith(".tgz"):
            import tarfile

            archive = folder / name
            fetch(BASE + name, str(archive))

            with tarfile.open(archive) as bundle:
                member = next(m for m in bundle.getmembers() if m.name.endswith("cloudflared"))
                member.name = target.name
                bundle.extract(member, folder)

            archive.unlink()
        else:
            fetch(BASE + name, str(target))

    target.chmod(target.stat().st_mode | stat.S_IXUSR)

    return str(target)


def tailscale_url(port: int, runner=subprocess.run, which=shutil.which) -> str | None:
    """An https URL through `tailscale serve`, if Tailscale is installed and connected."""

    if not which("tailscale"):
        return None

    status = runner(["tailscale", "status", "--json"], capture_output=True, text=True, timeout=15)

    if status.returncode != 0:
        return None

    import json

    try:
        dns = json.loads(status.stdout)["Self"]["DNSName"].rstrip(".")

    except (ValueError, KeyError):
        return None

    served = runner(["tailscale", "serve", "--bg", "--https=443", f"https+insecure://127.0.0.1:{port}"],
                    capture_output=True, text=True, timeout=30)

    return f"https://{dns}" if served.returncode == 0 else None


class QuickTunnel:
    def __init__(self, binary: str, port: int, popen=subprocess.Popen):
        self.binary, self.port, self._popen = binary, port, popen
        self.url: str | None = None
        self.process = None

    def start(self, timeout: float = 40.0) -> str:
        self.process = self._popen([self.binary, "tunnel", "--no-autoupdate", "--url", f"https://127.0.0.1:{self.port}", "--no-tls-verify"],
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        found = threading.Event()

        def read():
            for line in self.process.stdout:
                match = TRY_CLOUDFLARE.search(line)

                if match and not self.url:
                    self.url = match.group(0)
                    found.set()

        threading.Thread(target=read, daemon=True, name="riya-tunnel").start()

        if not found.wait(timeout):
            self.stop()

            raise TunnelError("The tunnel did not come up in time.")

        return self.url

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.terminate()

        self.url = None


def open_tunnel(port: int, ask, which=shutil.which, runner=subprocess.run, download=download_cloudflared, popen=subprocess.Popen):
    """Returns (url, handle). `ask(question)->bool` is used before any download."""

    url = tailscale_url(port, runner, which)

    if url:
        return url, None

    binary = find_cloudflared(which)

    if binary is None:
        if not ask("This needs Cloudflare's free 'cloudflared' tool (an official download, about 40 MB, saved in ~/.riya/bin). Download it now?"):
            raise TunnelError("Cancelled: no tunnel without cloudflared (or Tailscale).")

        binary = download()

    tunnel = QuickTunnel(binary, port, popen)

    return tunnel.start(), tunnel
