"""The hands-free loop: wake word -> listen -> agent -> spoken reply."""

from __future__ import annotations

import difflib
import re

YES = {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "go", "proceed", "confirm", "approved", "affirmative"}
NO = {"no", "nope", "nah", "cancel", "stop", "don't", "dont", "negative", "decline", "deny"}
QUIT = ("stop listening", "go to sleep", "goodbye", "good bye", "exit voice", "quit voice")


# Words in any script: letters, digits and the vowel signs Indic and Thai scripts write as separate marks.
WORD = re.compile(r"(?:[^\W_]|'|[\u0300-\u036f\u0900-\u0dff\u0e00-\u0e7f])+")


def normalize(text: str) -> list[str]:
    return WORD.findall(text.lower())


def parse_yes_no(text: str) -> bool | None:
    words = set(normalize(text))

    if words & NO:
        return False

    if words & YES or "do it" in text.lower() or "go ahead" in text.lower():
        return True

    return None


def split_wake_word(text: str, wake_words: list[str], threshold: float = 0.75):
    """If the phrase starts with (or contains early) a wake word, return
    (True, rest_of_phrase); otherwise (False, "")."""

    words = normalize(text)

    for index, word in enumerate(words[:3]):
        for wake in wake_words:
            if word == wake or difflib.SequenceMatcher(None, word, wake).ratio() >= threshold:
                return True, " ".join(words[index + 1:])

    return False, ""


WAITING = ("what's waiting", "what is waiting", "whats waiting", "anything waiting", "pending approvals", "what needs approval")
UNDO = ("undo the last change", "undo last change", "undo that change", "undo the last thing")
APPROVE = {"approve", "approved", "accept", "allow"}
REJECT = {"reject", "deny", "decline", "refuse"}
ORDINALS = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "last": -1, "latest": -1, "newest": -1}


def describe_hold(hold: dict) -> str:
    """A pending hold in plain words."""

    source = hold["source"].split(":")[0]
    who = {"automation": "An automation", "mcp": "An MCP client", "device": "Another device", "daemon": "A background job"}.get(source, "Something")

    return f"{who} wants to {hold['summary'].replace('_', ' ')}"


def pick_hold(holds: list[dict], words: list[str]) -> dict | None:
    """'approve' -> the newest; 'approve the first one' -> the oldest."""

    if not holds:
        return None

    for word in words:
        if word in ORDINALS:
            index = ORDINALS[word]

            return holds[index] if -len(holds) <= index < len(holds) else None

    return holds[-1]


def describe_action(tool, arguments: dict) -> str:
    args = ", ".join(f"{key} {value}" for key, value in arguments.items())
    name = tool.name.replace("_", " ").replace(".", " ")

    return f"{name} {args}".strip()


class VoiceAssistant:
    def __init__(self, stt, tts, mic, run_goal, wake_words=None, emit=print, hotkey_wait=None,
                 wake_required: bool = True, wake_detector=None, guard=None, approver=None, undoer=None):
        """run_goal(goal, confirm) -> object with .summary (an AgentResult)."""

        self.stt = stt
        self.tts = tts
        self.mic = mic
        self.run_goal = run_goal
        self.wake_words = [w.lower() for w in (wake_words or ["riya"])]
        self.emit = emit
        self.hotkey_wait = hotkey_wait
        self.wake_required = wake_required
        self.wake_detector = wake_detector
        # Approvals pieces: pending holds, a function that runs one, one that undoes a change.
        self.guard, self.approver, self.undoer = guard, approver, undoer
        self.running = True

    def say(self, text: str) -> None:
        self.emit(f"RIYA: {text}")

        try:
            self.tts.speak(text)

        except Exception as error:
            self.emit(f"(could not speak: {error})")

    def listen(self) -> str:
        pcm = self.mic.record()

        if not pcm:
            return ""

        text = self.stt.transcribe(pcm)

        if text:
            self.emit(f"You: {text}")

        return text

    def confirm(self, tool, arguments: dict) -> bool:
        question = f"I need your OK to {describe_action(tool, arguments)}. Yes or no?"

        for _ in range(2):
            self.say(question)
            answer = parse_yes_no(self.listen())

            if answer is not None:
                return answer

            question = "Sorry, please say yes or no."

        self.say("I did not hear a clear yes, so I will not do it.")

        return False

    def handle(self, command: str) -> None:
        lowered = command.lower()

        if any(phrase in lowered for phrase in QUIT):
            self.say("Okay, going quiet. Goodbye.")
            self.running = False

            return

        if self.guard is not None and self.handle_approvals(lowered):
            return

        try:
            result = self.run_goal(command, self.confirm)
            self.say(result.summary or "Done.")

        except Exception as error:
            self.say(f"Sorry, that failed: {error}")

    def handle_approvals(self, lowered: str) -> bool:
        """Spoken approvals. True when the phrase was about approvals/undo."""

        words = normalize(lowered)
        pending = self.guard.holds("pending")

        if any(phrase in lowered for phrase in WAITING):
            if not pending:
                self.say("Nothing is waiting for your approval.")
            else:
                items = "; ".join(f"{i + 1}, {describe_hold(h)}" for i, h in enumerate(pending[:5]))
                self.say(f"{len(pending)} waiting. {items}. Say approve or reject.")

            return True

        if any(phrase in lowered for phrase in UNDO):
            change = next((c for c in reversed(self.guard.changes(50)) if c.get("undo") and c["status"] == "applied"), None)

            if change is None or self.undoer is None:
                self.say("There is no change I can undo.")
            else:
                try:
                    self.say(self.undoer(change["id"]))

                except Exception as error:
                    self.say(f"I could not undo it: {error}")

            return True

        word_set = set(words)
        wants_approve = bool(word_set & APPROVE) or (words == ["yes"] and bool(pending))
        wants_reject = bool(word_set & REJECT) or (words == ["no"] and bool(pending))

        if not (wants_approve or wants_reject) or len(words) > 6:
            return False

        if wants_approve and "all" in word_set:
            targets = pending
        else:
            hold = pick_hold(pending, words)
            targets = [hold] if hold else []

        if not targets:
            self.say("Nothing is waiting for your approval.")

            return True

        for hold in targets:
            if wants_reject:
                self.guard.deny(hold["id"])
                self.say("Rejected.")

                continue

            try:
                done = self.approver(hold["id"]) if self.approver else "no approver is set up"
                self.say(f"Approved. {done}")

            except Exception as error:
                self.say(f"I could not run it: {error}")

        return True

    def step(self) -> None:
        """One turn of the loop (wait for wake word or hotkey, then act)."""

        if self.hotkey_wait is not None:
            self.hotkey_wait()
            self.say("Listening.")
            command = self.listen()

            if command:
                self.handle(command)

            return

        if self.wake_detector is not None and self.wake_required:
            # Cheap always-on keyword spotting; the big recogniser only runs after it fires.
            if not self.mic.wait_for(self.wake_detector, timeout=30):
                return

            self.say("Yes?")
            command = self.listen()

            if command:
                self.handle(command)

            return

        heard = self.listen()

        if not heard:
            return

        woke, rest = split_wake_word(heard, self.wake_words)

        if not woke and self.wake_required:
            return

        if not woke:
            rest = heard

        if not rest:
            self.say("Yes?")
            rest = self.listen()

        if rest:
            self.handle(rest)

    def run(self, max_turns: int | None = None) -> None:
        self.emit(f"Listening. Say \"{self.wake_words[0].title()}\" followed by what you need. "
                  "Say \"stop listening\" to end.")
        turns = 0

        while self.running and (max_turns is None or turns < max_turns):
            turns += 1
            self.step()


class HoldAnnouncer:
    """Speaks each newly pending hold once while the voice loop runs."""

    def __init__(self, guard, say, interval: float = 3.0):
        self.guard, self.say, self.interval = guard, say, interval
        self.seen: set[str] = {h["id"] for h in guard.holds("pending")}  # old ones are not news
        self._stop = None

    def check(self) -> list[str]:
        spoken = []

        for hold in self.guard.holds("pending"):
            if hold["id"] not in self.seen:
                self.seen.add(hold["id"])
                text = f"{describe_hold(hold)}. Say approve or reject."
                self.say(text)
                spoken.append(text)

        return spoken

    def start(self):
        import threading

        self._stop = threading.Event()

        def loop():
            while not self._stop.wait(self.interval):
                try:
                    self.check()
                except Exception:
                    pass

        threading.Thread(target=loop, daemon=True, name="riya-hold-announcer").start()

    def stop(self) -> None:
        if self._stop:
            self._stop.set()
