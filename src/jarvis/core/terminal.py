from prompt_toolkit import PromptSession
from prompt_toolkit.history import FileHistory

from pathlib import Path

from jarvis.core.completer import JarvisCompleter


home = Path.home()

history_file = home / ".jarvis" / "prompt_history"


session = PromptSession(
    history=FileHistory(str(history_file)),
    completer=JarvisCompleter(),
    complete_while_typing=False,
)


def read(prompt: str):

    return session.prompt(prompt)