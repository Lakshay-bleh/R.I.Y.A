"""The small spoken command set RIYA listens for while it is busy (barge-in).

While a task runs the owner can say "Riya stop", "approve", "deny" or "also <something>" and it acts
at once. This is a tiny, strict recogniser: only short utterances count, so ordinary talk in the room
cannot stop or approve anything by accident. Approve and deny only count while something is waiting
for an answer.
"""

from __future__ import annotations

from riya.voice.assistant import normalize

FILLERS = {"riya", "ria", "rhea", "reya", "hey", "ok", "okay", "please", "now", "just", "right", "so", "um", "uh", "and"}

STOP = {
    "stop", "cancel", "abort", "halt", "enough", "stop it", "stop that", "stop this", "cancel it", "cancel that", "cancel this",
    "stop working", "stop it now", "that's enough", "that is enough", "enough now", "never mind", "nevermind", "stop everything",
    "stop the task", "cancel the task", "stop doing that", "stop doing it",
}
APPROVE = {"approve", "approved", "yes", "yeah", "yep", "yup", "do it", "go ahead", "go on", "proceed", "confirm", "sure", "yes do it",
           "yes go ahead", "yes please", "approve it", "approve that"}
DENY = {"deny", "denied", "no", "nope", "nah", "don't", "dont", "do not", "don't do it", "do not do it", "reject", "decline",
        "reject it", "deny it", "no don't", "no do not", "don't do that"}
NOTE_STARTS = ("also", "add", "and also", "additionally", "one more thing", "plus")


def parse_barge(text: str, pending: bool = False) -> tuple[str, str]:
    """-> (kind, argument): kind is "stop", "approve", "deny", "note" or "" (nothing for us)."""

    words = [w for w in normalize(text) if w not in FILLERS]

    if not words:
        return "", ""

    phrase = " ".join(words)

    if phrase in STOP or (len(words) <= 3 and words[0] in ("stop", "cancel", "abort", "halt")):
        return "stop", ""

    if pending and len(words) <= 4:
        if phrase in DENY or words[0] in ("deny", "reject", "decline"):
            return "deny", ""

        if phrase in APPROVE or words[0] in ("approve", "approved"):
            return "approve", ""

    # "also <x>" / "add <x>" (the leading "and" was dropped as a filler above, so "and also" arrives as "also")
    plain = [w for w in normalize(text) if w not in {"riya", "ria", "rhea", "reya", "hey", "ok", "okay", "please"}]

    for start in NOTE_STARTS:
        head = start.split()

        if plain[:len(head)] == head and len(plain) - len(head) >= 2:
            return "note", " ".join(plain[len(head):])

    return "", ""
