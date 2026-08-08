from jarvis.core.notes_store import (
    add_note,
    get_notes,
    get_note,
    delete_note,
    clear_notes,
)


def note_command(args):
    """Handle the note command."""

    if not args:
        _show_usage()
        return

    action = args[0].lower()

    # -----------------------------------------
    # note add <text>
    # -----------------------------------------

    if action == "add":

        if len(args) < 2:
            print("Usage: note add <text>")
            return

        text = " ".join(args[1:])

        if add_note(text):
            print("Note added.")
        else:
            print("Could not add note.")

        return

    # -----------------------------------------
    # note list
    # -----------------------------------------

    if action == "list":

        notes = get_notes()

        if not notes:
            print("No notes.")
            return

        for index, note in enumerate(notes, start=1):
            print(f"{index}. {note}")

        return

    # -----------------------------------------
    # note show <number>
    # -----------------------------------------

    if action == "show":

        if len(args) != 2:
            print("Usage: note show <number>")
            return

        try:
            index = int(args[1])
        except ValueError:
            print("Note number must be a number.")
            return

        note = get_note(index)

        if note is None:
            print("Note not found.")
            return

        print(note)

        return

    # -----------------------------------------
    # note delete <number>
    # -----------------------------------------

    if action == "delete":

        if len(args) != 2:
            print("Usage: note delete <number>")
            return

        try:
            index = int(args[1])
        except ValueError:
            print("Note number must be a number.")
            return

        if delete_note(index):
            print("Note deleted.")
        else:
            print("Note not found.")

        return

    # -----------------------------------------
    # note clear
    # -----------------------------------------

    if action == "clear":

        clear_notes()

        print("All notes cleared.")

        return

    # -----------------------------------------
    # Unknown action
    # -----------------------------------------

    print(f"Unknown note command: {action}")
    _show_usage()


def _show_usage():
    print(
        """
Usage:
  note add <text>
  note list
  note show <number>
  note delete <number>
  note clear
"""
    )