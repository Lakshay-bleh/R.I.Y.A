from pathlib import Path

home = Path.home()
jarvis_dir = home / ".jarvis"
history_file = jarvis_dir / "history.txt"


def initialize_storage():
    """Create the history file if it doesn't exist."""
    jarvis_dir.mkdir(parents=True, exist_ok=True)
    history_file.touch(exist_ok=True)


def get_history():
    """Return all commands from history."""

    with history_file.open("r") as file:
        return [
            line.strip()
            for line in file
            if line.strip()
        ]