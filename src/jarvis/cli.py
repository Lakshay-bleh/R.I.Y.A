from jarvis.commands.history import add_history
from jarvis.core.registry import commands
from jarvis.core.history_store import history

def wrong_command(command):
    print(f"Unknown command: {command}")
    print("Type 'help' to see available commands.\n")

def main():
    while True:
        user_input = input("jarvis > ").strip().lower()

        command = commands.get(user_input)

        if command:
            command()
        else:
            wrong_command(user_input)

        add_history(user_input)