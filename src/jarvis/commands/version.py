import subprocess

def get_version(args):
    try:
        curr_version = subprocess.check_output(
            ["git", "describe", "--tags", "--abbrev=0"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        print("JARVIS ",curr_version)
    except subprocess.CalledProcessError:
        print("JARVIS 0.0.0-dev")
    