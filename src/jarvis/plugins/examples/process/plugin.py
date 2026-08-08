from jarvis.plugins.api import Plugin, PluginContext, Command

from jarvis.plugins.examples.process.client import (
    list_processes,
    find_process,
    process_info,
    kill_process,
    process_tree,
    current_process,
)


class ProcessPlugin(Plugin):

    @property
    def name(self) -> str:
        return "process"

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def description(self) -> str:
        return "Process management commands for JARVIS."

    def setup(self, context: PluginContext):

        self.context = context

        commands = [
            Command(
                "ps",
                "List running processes.",
                "ps",
                self.ps,
            ),

            Command(
                "process-find",
                "Find a process by name.",
                "process-find <name>",
                self.process_find,
            ),

            Command(
                "process-info",
                "Show information about a process.",
                "process-info <pid>",
                self.process_info,
            ),

            Command(
                "process-kill",
                "Terminate a process.",
                "process-kill <pid>",
                self.process_kill,
            ),

            Command(
                "process-force-kill",
                "Force kill a process.",
                "process-force-kill <pid>",
                self.process_force_kill,
            ),

            Command(
                "process-tree",
                "Show a process tree.",
                "process-tree <pid>",
                self.process_tree,
            ),

            Command(
                "process-self",
                "Show information about JARVIS.",
                "process-self",
                self.process_self,
            ),
        ]

        for command in commands:
            context.register_command(command)

    def shutdown(self):
        pass

    # ========================================================
    # Helper
    # ========================================================

    @staticmethod
    def output(result):
        success, output = result

        if output:
            print(output)

    # ========================================================
    # Commands
    # ========================================================

    def ps(self, args):
        self.output(list_processes())

    def process_find(self, args):

        if not args:
            print("Usage: process-find <name>")
            return

        self.output(
            find_process(" ".join(args))
        )

    def process_info(self, args):

        if not args:
            print("Usage: process-info <pid>")
            return

        self.output(
            process_info(args[0])
        )

    def process_kill(self, args):

        if not args:
            print("Usage: process-kill <pid>")
            return

        self.output(
            kill_process(args[0])
        )

    def process_force_kill(self, args):

        if not args:
            print("Usage: process-force-kill <pid>")
            return

        self.output(
            kill_process(
                args[0],
                force=True,
            )
        )

    def process_tree(self, args):

        if not args:
            print("Usage: process-tree <pid>")
            return

        self.output(
            process_tree(args[0])
        )

    def process_self(self, args):
        self.output(current_process())