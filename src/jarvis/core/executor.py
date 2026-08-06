# Execute the commands
from jarvis.core.aliases import aliases
from jarvis.core.registry import commands
from jarvis.core.expander import expand


def wrong_command(command):
    print(f"Unknown command: {command}")
    print("Type 'help' to see available commands.\n")


def execute(parsed):

    parsed = expand(parsed)

    resolved = aliases.get(parsed.command, parsed.command)
    command = commands.get(resolved)

    if command:
        command(parsed.args)
    else:
        wrong_command(parsed.command)
