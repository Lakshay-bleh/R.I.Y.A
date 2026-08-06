from pathlib import Path

from prompt_toolkit import PromptSession
from prompt_toolkit.history import FileHistory

from jarvis.core.completer import JarvisCompleter


home = Path.home()

jarvis_dir = home / ".jarvis"

history_file = jarvis_dir / "history.txt"

# Built on first use rather than at import time. Creating a PromptSession
# touches the terminal, so doing it at import broke `jarvis --version` on
# machines without a TTY (CI) and forced a mkdir on every import.
_session = None


def _get_session():
    global _session

    if _session is None:
        jarvis_dir.mkdir(parents=True, exist_ok=True)
        _session = PromptSession(
            history=FileHistory(str(history_file)),
            completer=JarvisCompleter(),
            complete_while_typing=False,
        )

    return _session


def read(prompt):
    return _get_session().prompt(prompt)
