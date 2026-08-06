#Backend for history.py
from pathlib import Path


history = []

# Storage function
# If .jarvis exists, ok. If not, create it

#home path
home = Path.home()
# ~/.jarvis
jarvis_dir = home / ".jarvis"

def initialize_storage():
    jarvis_dir.mkdir(exist_ok=True)
    print(home)


# Load the history.txt
# Save commands to disk
# Return history
def add_history(his):
    history.append(his)
