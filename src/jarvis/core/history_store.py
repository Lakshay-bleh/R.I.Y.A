#Backend for history.py
from pathlib import Path

history = []
MAX_HISTORY = 1000


#home path
home = Path.home()
jarvis_dir = home / ".jarvis"
history_file = jarvis_dir / "history.txt"


# Load the history.txt
def load_history():
    """Load history from history.txt into memory."""
    history.clear()

    with history_file.open("r") as file:
        for line in file:
            command = line.strip()

            if command:
                history.append(command)
    if len(history) > MAX_HISTORY:
        history[:] = history[-MAX_HISTORY:]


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

    if not command:
        return

    history.append(command)

    # Keep only the latest MAX_HISTORY commands
    if len(history) > MAX_HISTORY:
        history.pop(0)

        # Rewrite the entire file
        with history_file.open("w") as file:
            for cmd in history:
                file.write(cmd + "\n")
    else:
        # Just append the new command
        with history_file.open("a") as file:
            file.write(command + "\n")