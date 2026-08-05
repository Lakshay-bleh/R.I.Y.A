import subprocess
import platform

def clear_terminal(args):
    system = platform.system().lower()

    if system in {"linux", "darwin"}:
        subprocess.run(["clear"])

    elif system == "windows":
        subprocess.run("cls", shell=True)