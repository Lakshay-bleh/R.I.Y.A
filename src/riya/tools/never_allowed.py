"""Things RIYA will never do, even with autonomous mode on.

A small, deliberately blunt list: wiping disks and the filesystem root.
Everything else dangerous is still allowed, but only after confirmation
(or in explicit autonomous mode).
"""

from __future__ import annotations

import re

_P = re.IGNORECASE

NEVER_ALLOWED = [
    (re.compile(r"\brm\s+(-\S+\s+)*(/|/\*|~|~/|\$HOME)(\s|$)", _P), "recursive delete of / or home"),
    (re.compile(r"--no-preserve-root", _P), "rm --no-preserve-root"),
    (re.compile(r"\bmkfs(\.\w+)?\b", _P), "formatting a disk (mkfs)"),
    (re.compile(r"\bwipefs\b", _P), "wiping filesystem signatures"),
    (re.compile(r"\bdd\b[^|;&]*\bof=/dev/(sd|nvme|hd|vd|mmcblk|disk|rdisk)", _P), "writing raw to a disk"),
    (re.compile(r"\bshred\b[^|;&]*/dev/", _P), "shredding a device"),
    (re.compile(r">\s*/dev/(sd|nvme|hd|vd|mmcblk|disk)", _P), "overwriting a disk device"),
    (re.compile(r":\(\)\s*\{.*\}\s*;\s*:", _P), "fork bomb"),
    (re.compile(r"\bformat\s+(/\w+\s+)*[a-z]:", _P), "formatting a drive"),
    (re.compile(r"\bformat-volume\b", _P), "formatting a volume"),
    (re.compile(r"\b(clear-disk|remove-partition|initialize-disk)\b", _P), "wiping a disk"),
    (re.compile(r"\bdiskpart\b.*\b(clean|clean all)\b", _P | re.S), "diskpart clean"),
    (re.compile(r"\b(del|erase)\b[^|;&]*/[sfq][^|;&]*\s[a-z]:\\?\s*(\*)?\s*$", _P), "deleting a whole drive"),
    (re.compile(r"\b(rd|rmdir)\s+/s[^|;&]*\s[a-z]:\\?\s*$", _P), "deleting a whole drive"),
    (
        re.compile(r"remove-item\b[^|;&]*\s[a-z]:\\?\*?(\s|$)[^|;&]*", _P),
        "deleting a whole drive",
    ),
    (re.compile(r"\bcipher\s+/w", _P), "wiping free space"),
    (re.compile(r"\bbcdedit\b.*\b/delete\b", _P), "deleting boot entries"),
    (re.compile(r"\bdiskutil\s+(erase|secureerase|partitiondisk|zerodisk|apfs\s+deletecontainer)", _P), "erasing a disk"),
    (re.compile(r"\bchmod\s+-R\s+0*(000|777)\s+/(\s|$)", _P), "recursive chmod of /"),
]

# Tools whose string arguments are executed as commands.
COMMAND_TOOLS = {"os.run", "shell.execute", "system.root_run"}


def _strings(value):
    if isinstance(value, str):
        yield value

    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)

    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _strings(item)


def blocked_reason(text: str) -> str | None:
    """Why this command text can never run, or None."""

    for pattern, reason in NEVER_ALLOWED:
        if pattern.search(text):
            return reason

    return None


def check_call(tool_name: str, arguments: dict | None) -> str | None:
    """Reason a tool call is never allowed, or None."""

    if tool_name not in COMMAND_TOOLS:
        return None

    for text in _strings(arguments or {}):
        reason = blocked_reason(text)

        if reason:
            return reason

    return None
