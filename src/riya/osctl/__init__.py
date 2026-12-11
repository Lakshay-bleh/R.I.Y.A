"""Per-OS control backends (Windows, Linux, macOS)."""

import platform

from riya.osctl.base import OSBackend, OSControlError, Unsupported


def get_backend(system: str | None = None, **kwargs) -> OSBackend:
    system = system or platform.system()

    if system == "Windows":
        from riya.osctl.windows import WindowsBackend

        return WindowsBackend(**kwargs)

    if system == "Darwin":
        from riya.osctl.macos import MacBackend

        return MacBackend(**kwargs)

    if system == "Linux":
        from riya.osctl.linux import LinuxBackend, ensure_session_env

        ensure_session_env()

        return LinuxBackend(**kwargs)

    raise Unsupported(f"Unsupported operating system: {system}")


__all__ = ["OSBackend", "OSControlError", "Unsupported", "get_backend"]
