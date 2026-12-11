"""The hands-free loop: wake word -> listen -> agent -> spoken reply."""

from __future__ import annotations

import difflib
import re

YES = {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "go", "proceed", "confirm", "approved", "affirmative"}
NO = {"no", "nope", "nah", "cancel", "stop", "don't", "dont", "negative", "decline", "deny"}
QUIT = ("stop listening", "go to sleep", "goodbye", "good bye", "exit voice", "quit voice")


def normalize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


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


def describe_action(tool, arguments: dict) -> str:
    args = ", ".join(f"{key} {value}" for key, value in arguments.items())
    name = tool.name.replace("_", " ").replace(".", " ")

    return f"{name} {args}".strip()


class VoiceAssistant:
    def __init__(self, stt, tts, mic, run_goal, wake_words=None, emit=print, hotkey_wait=None,
                 wake_required: bool = True, wake_detector=None):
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

        try:
            result = self.run_goal(command, self.confirm)
            self.say(result.summary or "Done.")

        except Exception as error:
            self.say(f"Sorry, that failed: {error}")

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
