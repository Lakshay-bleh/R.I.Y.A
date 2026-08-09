import subprocess
import sys


def run_pip(args, timeout=120):
    try:

        # sys.exectuable -m pip is being used because it ensures JARVIS ↓ current Python  ↓ current environment ↓  pip 
        result = subprocess.run(
            [sys.executable, "-m", "pip", *args],
            capture_output=True,
            text=True,
            timeout=timeout,
        )

        output = result.stdout.strip()
        error = result.stderr.strip()

        if result.returncode != 0:
            return False, error or output or "pip command failed."

        return True, output

    except subprocess.TimeoutExpired:
        return False, "pip command timed out."

    except Exception as e:
        return False, f"Package manager error: {e}"


def install(package):
    return run_pip(["install", package])


def uninstall(package):
    return run_pip(
        ["uninstall", "-y", package]
    )


def update(package):
    return run_pip(
        ["install", "--upgrade", package]
    )


def list_packages():
    return run_pip(["list"])


def show(package):
    return run_pip(["show", package])


def freeze():
    return run_pip(["freeze"])


def outdated():
    return run_pip(
        ["list", "--outdated"]
    )


def check():
    return run_pip(["check"])


def pip_version():
    return run_pip(["--version"])  
