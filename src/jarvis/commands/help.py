from jarvis.core.help_data import help_data
from jarvis.core.aliases import aliases


def help_menu(args):
    # Show all commands
    if not args:
        print("\nAvailable Commands\n")
        print(f"{'Command':<12} Description")
        print("-" * 50)

        for command, info in help_data.items():
            print(f"{command:<12} {info['description']}")

        print("\nType 'help <command>' for detailed help.\n")
        return

    # Resolve aliases
    command = aliases.get(args[0].lower(), args[0].lower())

    # Unknown command
    if command not in help_data:
        print(f"help: Unknown command '{args[0]}'")
        return

    info = help_data[command]

    print()
    print(f"Command      : {command}")
    print(f"Description  : {info['description']}")
    print(f"Usage        : {info['usage']}")

    # Arguments
    if "arguments" in info:
        print("Arguments    :")

        for line in info["arguments"].split("\n"):
            print(f"               {line}")

    # Examples
    print("Examples     :")

    for line in info["example"].split("\n"):
        print(f"               {line}")

    # Aliases
    command_aliases = [
        alias
        for alias, real_command in aliases.items()
        if real_command == command
    ]

    if command_aliases:
        print(f"Aliases      : {', '.join(command_aliases)}")

    print()