#Backend for history.py
from pathlib import Path


history = []

# Storage function
# If .jarvis exists, ok. If not, create it

#home path
home = Path.home()
jarvis_dir = home / ".jarvis"
history_file = jarvis_dir / "history.txt"

def load_history():
    """Load history from history.txt into memory."""
    history.clear()

    with history_file.open("r") as file:
        for line in file:
            command = line.strip()

            if command:
                history.append(command)

def initialize_history():
    """Create history.txt if it doesn't exist."""
    history_file.touch(exist_ok=True)
    load_history()
    # print(history)


def initialize_storage():
    """Initialize JARVIS storage."""
    jarvis_dir.mkdir(exist_ok=True)
    initialize_history()


# Load the history.txt
# Save commands to disk
# Return history
def add_history(his):
    history.append(his)
