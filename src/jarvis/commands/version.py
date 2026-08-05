import subprocess

def get_version():
    try:
        curr_version = subprocess.check_output(
            ["git", "describe", "--tags", "--abbrev=0"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        print(curr_version)
    except subprocess.CalledProcessError:
        print("0.0.0-dev")
    