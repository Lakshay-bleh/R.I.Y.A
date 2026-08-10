# src/jarvis/commands/history.py

from jarvis.core.history_store import get_history


def show_history(args):
    history = get_history()

    for i, command in enumerate(history, start=1):
        print(f"{i:>4}  {command}")