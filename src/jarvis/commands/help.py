from jarvis.core.aliases import aliases
from jarvis.core.help_data import help_data


def _plugin_entries():
    """Help entries for commands registered at runtime by plugins.

    Built from live registrations, so a plugin the user just created through
    `plugin-new` is documented without touching help_data.
    """

    try:
        from jarvis.core.registry import command_info

    except Exception:
        return {}

    entries = {}

    for name, info in command_info.items():

        if name in help_data:
            continue

        plugin = info.get("plugin")

        entries[name] = {
            "description": info.get("description") or name,
            "usage": info.get("usage") or name,
            "category": f"Plugin: {plugin}" if plugin else "Plugins",
            "example": info.get("usage") or name,
            "plugin": plugin,
        }

    return entries


def _all_entries():
    entries = dict(help_data)
    entries.update(_plugin_entries())
    return entries


def help_menu(args):
    entries = _all_entries()

    # Show all commands
    if not args:
        print("\nAvailable Commands\n")

        # Group by category, keeping each category's first-seen order. The
        # previous version only printed a header when the category changed,
        # so a category split across the data (General, then exit at the end)
        # printed its heading twice.
        grouped = {}

        for command, info in entries.items():
            category = info.get("category", "General")
            grouped.setdefault(category, []).append((command, info))

        for category, items in grouped.items():

            print(f"\n{category}")
            print("-" * len(category))

            for command, info in items:
                print(f"{command:<20} {info['description']}")

        print("\nType 'help <command>' for detailed help.\n")
        return

    # Resolve aliases
    command = aliases.get(args[0].lower(), args[0].lower())

    if command not in entries:
        print(f"help: Unknown command '{args[0]}'")
        return

    info = entries[command]

    print()
    print(f"Command      : {command}")
    print(f"Description  : {info['description']}")
    print(f"Usage        : {info['usage']}")

    if info.get("plugin"):
        print(f"Provided by  : {info['plugin']} plugin")

    if "arguments" in info:
        print("\nArguments:")

        for line in info["arguments"].split("\n"):
            print(f"  {line}")

    if info.get("example"):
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
