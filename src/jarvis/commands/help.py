from jarvis.core.help_data import help_data
from jarvis.core.aliases import aliases


def help_menu(args):
    # Show all commands
    if not args:
        print("\nAvailable Commands\n")

        current_category = None

        for command, info in help_data.items():

            category = info.get("category", "General")

            if category != current_category:
                current_category = category
                print(f"\n{category}")
                print("-" * len(category))

            print(f"{command:<12} {info['description']}")

        print("\nType 'help <command>' for detailed help.\n")
        return

    # Resolve aliases
    command = aliases.get(args[0].lower(), args[0].lower())

    if command not in help_data:
        print(f"help: Unknown command '{args[0]}'")
        return

    info = help_data[command]

    print()
    print(f"Command      : {command}")
    print(f"Description  : {info['description']}")
    print(f"Usage        : {info['usage']}")

    if "arguments" in info:
        print("\nArguments:")

        for line in info["arguments"].split("\n"):
            print(f"  {line}")

    print("\nExamples:")

    for line in info["example"].split("\n"):
        print(f"  {line}")

    if "notes" in info:
        print("\nNotes:")

        for line in info["notes"].split("\n"):
            print(f"  {line}")

    command_aliases = [
        alias
        for alias, real_command in aliases.items()
        if real_command == command
    ]

    if command_aliases:
        print(f"\nAliases      : {', '.join(command_aliases)}")

    print()