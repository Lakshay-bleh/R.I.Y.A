import socket
import subprocess
import time
from pathlib import Path


DEBUG_HOST = "127.0.0.1"
DEBUG_PORT = 9222

JARVIS_DIR = Path.home() / ".jarvis"
CHROMIUM_PROFILE = (
    Path.home()
    / "snap"
    / "chromium"
    / "common"
    / "jarvis-profile"
)


def is_debugging_available():
    """Check whether Chromium remote debugging is available."""

    try:
        with socket.create_connection(
            (DEBUG_HOST, DEBUG_PORT),
            timeout=1,
        ):
            return True

    except OSError:
        return False


def start_chromium():
    """Start Chromium with remote debugging enabled."""

    CHROMIUM_PROFILE.mkdir(
        parents=True,
        exist_ok=True,
    )

    print("[YT] Starting Chromium...")

    process = subprocess.Popen(
        [
            "chromium",
            "--remote-debugging-address=127.0.0.1",
            f"--remote-debugging-port={DEBUG_PORT}",
            f"--user-data-dir={CHROMIUM_PROFILE}",
            "--no-first-run",
            "--no-default-browser-check",
        ],
    )

    return process


def ensure_chromium():
    """
    Make sure Chromium is running with remote debugging.

    Returns True when port 9222 is available.
    """

    # Already running
    if is_debugging_available():
        print("[YT] Chromium debugging already available.")
        return True

    try:
        process = start_chromium()

    except FileNotFoundError:
        print("[YT] Chromium executable not found.")
        return False

    # Wait for Chromium to start
    for _ in range(40):

        if is_debugging_available():
            print("[YT] Chromium ready.")
            return True

        # Chromium exited before opening the port
        if process.poll() is not None:
            print(
                f"[YT] Chromium exited with code "
                f"{process.returncode}."
            )
            return False

        time.sleep(0.5)

    print(
        f"[YT] Chromium did not open port {DEBUG_PORT}."
    )

    return False