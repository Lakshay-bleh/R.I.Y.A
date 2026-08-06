#Backend for history.py
from pathlib import Path
from jarvis.core.config import get_config, config

history = []

#home path
home = Path.home()
jarvis_dir = home / ".jarvis"
history_file = jarvis_dir / "history.txt"


# Load the history.txt
def load_history():
    """Load history from history.txt into memory."""
    history.clear()
    max_history = get_config("history_limit")
    with history_file.open("r") as file:
        for line in file:
            command = line.strip()

            if command:
                history.append(command)
    if len(history) > max_history:
        history[:] = history[-max_history:]


# Storage function
# If .jarvis exists, ok. If not, create it
def initialize_history():
    """Create history.txt if it doesn't exist."""
    history_file.touch(exist_ok=True)
    load_history()


def initialize_storage():
    """Initialize JARVIS storage."""
    jarvis_dir.mkdir(exist_ok=True)
    initialize_history()


# Save commands to disk
def add_history(command):
    """Add a command to memory and persist it."""

    command = command.strip()
    max_history = get_config("history_limit")
    if not command:
        return

    history.append(command)

    # Keep only the latest MAX_HISTORY commands
    if len(history) > max_history:
        history.pop(0)

        # Rewrite the entire file
        with history_file.open("w") as file:
            for cmd in history:
                file.write(cmd + "\n")
    else:
        # Just append the new command
        with history_file.open("a") as file:
            file.write(command + "\n")