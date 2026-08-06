import shlex

from jarvis.core.config import initialize_config
from jarvis.core.environment import initialize_environment
from jarvis.core.history_store import initialize_storage
from jarvis.core.prompt import build_prompt
from jarvis.core.history_store import add_history
from jarvis.core.registry import commands
from jarvis.core.aliases import aliases

def wrong_command(command):
    print(f"Unknown command: {command}")
    print("Type 'help' to see available commands.\n")


def main():
    initialize_config()
    initialize_storage()
    initialize_environment()
    while True:
        prompt = build_prompt()
        raw_input = input(prompt).strip()

        if not raw_input:
            continue

        add_history(raw_input)

        try:
            parts = shlex.split(raw_input)
        except ValueError as e:
            print(f"Parse error: {e}")
            continue

        command_name = parts[0].lower()
        arguments = parts[1:]

        resolved_command = aliases.get(command_name, command_name)
        command = commands.get(resolved_command)

        if command:
            command(arguments)
        else:
            wrong_command(command_name)