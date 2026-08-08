import json
from pathlib import Path


JARVIS_DIR = Path.home() / ".jarvis"
NOTES_FILE = JARVIS_DIR / "notes.json"


def initialize_notes():
    """Create the notes storage file if it doesn't exist."""

    JARVIS_DIR.mkdir(parents=True, exist_ok=True)

    if not NOTES_FILE.exists():
        with NOTES_FILE.open("w") as file:
            json.dump([], file, indent=4)


def _load_notes():
    """Load notes from disk."""

    initialize_notes()

    try:
        with NOTES_FILE.open("r") as file:
            notes = json.load(file)

        if not isinstance(notes, list):
            return []

        return notes

    except (json.JSONDecodeError, OSError):
        return []


def _save_notes(notes):
    """Save notes to disk."""

    with NOTES_FILE.open("w") as file:
        json.dump(notes, file, indent=4)


def add_note(text):
    """Add a new note."""

    text = text.strip()

    if not text:
        return False

    notes = _load_notes()

    notes.append(text)

    _save_notes(notes)

    return True


def get_notes():
    """Return all notes."""

    return _load_notes()


def get_note(index):
    """Return a note using a 1-based index."""

    notes = _load_notes()

    if index < 1 or index > len(notes):
        return None

    return notes[index - 1]


def delete_note(index):
    """Delete a note using a 1-based index."""

    notes = _load_notes()

    if index < 1 or index > len(notes):
        return False

    notes.pop(index - 1)

    _save_notes(notes)

    return True


def clear_notes():
    """Delete all notes."""

    _save_notes([])

    return True