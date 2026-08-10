from riya.memory.manager import MemoryManager
from riya.memory.models import MemoryType


_manager = None


def get_manager() -> MemoryManager:
    """Return the shared manager, building it on first use."""

    global _manager

    if _manager is None:
        _manager = MemoryManager()

    return _manager


def reset_manager():
    """Drop the shared manager so the next call rebuilds it."""

    global _manager

    _manager = None


def _format(memory) -> str:
    """One memory on one line, id first so it can be copied."""

    parts = [f"{memory.id}  [{memory.type.value}]"]

    if memory.importance:
        parts.append(f"(!{memory.importance})")

    if memory.tags:
        parts.append("#" + " #".join(memory.tags))

    return " ".join(parts) + f"\n    {memory.value}"


def _print_all(memories, empty="No memories."):
    if not memories:
        print(empty)
        return

    for memory in memories:
        print(_format(memory))


def _parse_options(args):
    """Pull --type/--tag/--importance/--expires-in out of the arguments.

    Returns the remaining words and the options, or None if something
    was malformed. The caller has already printed nothing, so any
    error message here is the only one the user sees.
    """

    words = []
    options = {}

    index = 0

    while index < len(args):
        word = args[index]

        if word in ("--type", "--tag", "--importance", "--expires-in"):

            if index + 1 >= len(args):
                print(f"Missing value for {word}.")
                return None, None

            value = args[index + 1]

            if word == "--type":
                try:
                    options["memory_type"] = MemoryType.coerce(value)

                except ValueError:
                    print(f"Unknown memory type: {value}")
                    return None, None

            elif word == "--tag":
                options.setdefault("tags", []).append(value)

            elif word == "--importance":
                try:
                    options["importance"] = int(value)

                except ValueError:
                    print("Importance must be a whole number.")
                    return None, None

            else:
                try:
                    options["expires_in"] = float(value)

                except ValueError:
                    print("Expiry must be a number of seconds.")
                    return None, None

            index += 2

            continue

        words.append(word)

        index += 1

    return words, options


def memory_command(args):
    """Handle the memory command."""

    if not args:
        _show_usage()
        return

    action = args[0].lower()

    rest, options = _parse_options(args[1:])

    if rest is None:
        return

    manager = get_manager()

    # -----------------------------------------
    # memory add <text>
    # -----------------------------------------

    if action == "add":

        if not rest:
            print("Usage: memory add <text>")
            return

        try:
            memory = manager.remember(
                " ".join(rest),
                memory_type=options.get("memory_type", MemoryType.FACT),
                importance=options.get("importance", 0),
                tags=options.get("tags"),
                expires_in=options.get("expires_in"),
            )

        except ValueError as error:
            print(str(error))
            return

        print(f"Remembered as {memory.id}.")

        return

    # -----------------------------------------
    # memory list
    # -----------------------------------------

    if action == "list":

        try:
            memories = manager.list(
                memory_type=options.get("memory_type"),
                tags=options.get("tags"),
                min_importance=options.get("importance"),
            )

        except ValueError as error:
            print(str(error))
            return

        _print_all(memories)

        return

    # -----------------------------------------
    # memory show <id>
    # -----------------------------------------

    if action == "show":

        if len(rest) != 1:
            print("Usage: memory show <id>")
            return

        memory = manager.get(rest[0])

        if memory is None:
            print("Memory not found.")
            return

        print(_format(memory))

        if memory.metadata:
            print(f"    metadata: {memory.metadata}")

        if memory.expires_at:
            print(f"    expires: {memory.expires_at}")

        return

    # -----------------------------------------
    # memory search <text>
    # -----------------------------------------

    if action == "search":

        if not rest:
            print("Usage: memory search <text>")
            return

        try:
            memories = manager.search(
                " ".join(rest),
                memory_type=options.get("memory_type"),
                tags=options.get("tags"),
                min_importance=options.get("importance"),
            )

        except ValueError as error:
            print(str(error))
            return

        _print_all(memories, empty="Nothing matched.")

        return

    # -----------------------------------------
    # memory similar <text>
    # -----------------------------------------

    if action == "similar":

        if not rest:
            print("Usage: memory similar <text>")
            return

        memories = manager.similar(
            " ".join(rest),
            memory_type=options.get("memory_type"),
            tags=options.get("tags"),
        )

        _print_all(memories, empty="Nothing similar.")

        return

    # -----------------------------------------
    # memory forget <id>
    # -----------------------------------------

    if action == "forget":

        if len(rest) != 1:
            print("Usage: memory forget <id>")
            return

        if manager.delete(rest[0]):
            print("Memory forgotten.")
        else:
            print("Memory not found.")

        return

    # -----------------------------------------
    # memory tag <id> <tag>
    # -----------------------------------------

    if action == "tag":

        if len(rest) != 2:
            print("Usage: memory tag <id> <tag>")
            return

        try:
            memory = manager.add_tag(rest[0], rest[1])

        except ValueError as error:
            print(str(error))
            return

        if memory is None:
            print("Memory not found.")
            return

        print(f"Tagged {memory.id}.")

        return

    # -----------------------------------------
    # memory untag <id> <tag>
    # -----------------------------------------

    if action == "untag":

        if len(rest) != 2:
            print("Usage: memory untag <id> <tag>")
            return

        memory = manager.remove_tag(rest[0], rest[1])

        if memory is None:
            print("Memory not found.")
            return

        print(f"Untagged {memory.id}.")

        return

    # -----------------------------------------
    # memory tags
    # -----------------------------------------

    if action == "tags":

        tags = manager.tags()

        if not tags:
            print("No tags.")
            return

        for tag in tags:
            print(tag)

        return

    # -----------------------------------------
    # memory cleanup
    # -----------------------------------------

    if action == "cleanup":

        removed = manager.cleanup()

        print(f"Removed {removed} expired memories.")

        return

    # -----------------------------------------
    # memory count
    # -----------------------------------------

    if action == "count":

        print(manager.count())

        return

    # -----------------------------------------
    # memory clear
    # -----------------------------------------

    if action == "clear":

        manager.clear()

        print("All memories cleared.")

        return

    # -----------------------------------------
    # Unknown action
    # -----------------------------------------

    print(f"Unknown memory command: {action}")
    _show_usage()


def _show_usage():
    print(
        """
Usage:
  memory add <text> [--type <type>] [--tag <tag>] [--importance <n>] [--expires-in <seconds>]
  memory list [--type <type>] [--tag <tag>] [--importance <n>]
  memory show <id>
  memory search <text> [--type <type>] [--tag <tag>]
  memory similar <text> [--type <type>] [--tag <tag>]
  memory tag <id> <tag>
  memory untag <id> <tag>
  memory tags
  memory forget <id>
  memory cleanup
  memory count
  memory clear
"""
    )
