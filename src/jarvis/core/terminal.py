from pathlib import Path

from prompt_toolkit import PromptSession
from prompt_toolkit.history import FileHistory

from jarvis.core.completer import JarvisCompleter


home = Path.home()

jarvis_dir = home / ".jarvis"
jarvis_dir.mkdir(parents=True, exist_ok=True)

history_file = jarvis_dir / "history.txt"


session = PromptSession(
    history=FileHistory(str(history_file)),
    completer=JarvisCompleter(),
    complete_while_typing=False,
)


def read(prompt):
    return session.prompt(prompt)