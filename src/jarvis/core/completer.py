from prompt_toolkit.completion import Completer, Completion

from jarvis.core.registry import commands
from jarvis.core.aliases import aliases


class JarvisCompleter(Completer):

    def get_completions(self, document, complete_event):

        text = document.get_word_before_cursor()

        possibilities = sorted(
            list(commands.keys()) +
            list(aliases.keys())
        )

        for cmd in possibilities:
            if cmd.startswith(text):
                yield Completion(
                    cmd,
                    start_position=-len(text),
                )