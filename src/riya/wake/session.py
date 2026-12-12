"""The popup session: what happens between "Riya" and the popup closing.

This is the logic only (no windows): a state machine that the popup view polls
(snapshot()) and sends clicks to (act()). Everything it needs from the outside
(microphone capture, speech recognition, running a goal, speaking, the chime,
opening the window) is injected, so it is tested with fakes.

    idle -> listening -> thinking -> working -> answer -> (follow-up) listening ... -> closed
"""

from __future__ import annotations

import threading
import time

from riya.voice.assistant import normalize, parse_yes_no, split_wake_word

CLOSERS = ("never mind", "nevermind", "cancel", "stop", "close", "that's all", "that is all", "thanks", "thank you", "go away", "dismiss")
WAKE_WORDS = ["riya", "ria", "rhea"]


class PopupSession:
    def __init__(self, listen, transcribe, submit, speak, chime, open_view, follow_up_seconds: float = 8.0,
                 speak_enabled: bool = True, busy=None, clock=time.monotonic):
        self.listen = listen                # listen(start_timeout) -> pcm bytes ('' if nobody spoke)
        self.transcribe = transcribe        # transcribe(pcm) -> text
        self.submit = submit                # submit(goal) -> job (has .status .summary .events .pending, answer(bool))
        self.speak = speak                  # speak(text), blocking
        self.chime = chime
        self.open_view = open_view          # open_view(mode) -> None (spawns the window if not open)
        self.follow_up_seconds = follow_up_seconds
        self.speak_enabled = speak_enabled
        self.busy = busy or (lambda value: None)
        self.clock = clock
        self._lock = threading.Lock()
        self._typed: list[str] = []
        self._typed_event = threading.Event()
        self._closed_event = threading.Event()
        self.reset()

    def reset(self) -> None:
        self.state = "idle"
        self.mode = "voice"
        self.transcript = ""
        self.steps: list[str] = []
        self.answer = ""
        self.pending: str | None = None
        self.hint = ""
        self.seq = 0
        self.closed = True
        self.active = False
        self._job = None

    # -- what the window shows -------------------------------------------------------

    def _set(self, **changes) -> None:
        with self._lock:
            for key, value in changes.items():
                setattr(self, key, value)

            self.seq += 1

    def snapshot(self) -> dict:
        with self._lock:
            return {"seq": self.seq, "state": self.state, "mode": self.mode, "transcript": self.transcript, "steps": list(self.steps),
                    "answer": self.answer, "pending": self.pending, "hint": self.hint, "closed": self.closed}

    # -- what the window sends back --------------------------------------------------------

    def act(self, action: str, text: str = "") -> bool:
        if action == "close":
            self.close()

            return True

        if action == "submit" and text.strip():
            self._typed.append(text.strip())
            self._typed_event.set()

            return True

        if action in ("approve", "reject") and self._job_pending():
            self._answer_job(action == "approve")

            return True

        return False

    def close(self) -> None:
        self._closed_event.set()
        self._typed_event.set()
        self._set(closed=True, state="closed")

    # -- entry points --------------------------------------------------------------------------

    def start_voice(self, utterance: bytes | None = None) -> bool:
        """The wake word was heard. `utterance` is the audio that contained it (it may include the command)."""

        if self.active:
            return False

        self.active = True
        threading.Thread(target=self._run, args=("voice", utterance), daemon=True, name="riya-popup-session").start()

        return True

    def start_typed(self) -> bool:
        """Hotkey: open the popup with a text box."""

        if self.active:
            self.open_view("type")

            return False

        self.active = True
        threading.Thread(target=self._run, args=("type", None), daemon=True, name="riya-popup-session").start()

        return True

    # -- the conversation ---------------------------------------------------------------------------

    def _run(self, mode: str, utterance: bytes | None) -> None:
        self.busy(True)
        self._closed_event.clear()
        self._typed.clear()
        self._typed_event.clear()
        self._set(mode=mode, state="listening", transcript="", steps=[], answer="", pending=None, closed=False,
                  hint="Listening..." if mode == "voice" else "Type what you want and press Enter")

        try:
            if mode == "voice":
                self.chime()

            self.open_view(mode)
            first = True

            while not self._closed_event.is_set():
                goal = self._next_goal(mode, utterance if first else None, first)
                first = False

                if goal is None:
                    break

                if self._is_closer(goal):
                    break

                self._work(goal)

                if self._closed_event.is_set() or not self.follow_up_seconds:
                    break

                self._set(state="listening", hint="Listening for a follow-up...", transcript="")

            self._finish("")

        except Exception as error:
            self._set(answer=f"Something went wrong: {error}", state="answer")
            self._closed_event.wait(4)
            self._finish("")

        finally:
            self.busy(False)
            self.active = False

    def _next_goal(self, mode: str, utterance: bytes | None, first: bool) -> str | None:
        if mode == "type":
            return self._wait_typed(60 if first else 30)

        text = self._strip_wake(self.transcribe(utterance)) if utterance else ""

        if not text:
            self._set(state="listening", hint="Listening..." if first else "Listening for a follow-up...")
            pcm = self.listen(8.0 if first else self.follow_up_seconds)

            if not pcm:
                if first:
                    self._set(state="answer", answer="I did not hear anything.", hint="")
                    self._closed_event.wait(2.5)

                return None

            self._set(state="thinking", hint="Understanding...")
            text = self._strip_wake(self.transcribe(pcm))

            if not text:
                if first:
                    self._set(state="answer", answer="Sorry, I did not catch that.", hint="")
                    self._closed_event.wait(2.5)

                return None

        self._set(transcript=text)

        return text

    def _wait_typed(self, timeout: float) -> str | None:
        end = self.clock() + timeout

        while not self._closed_event.is_set() and self.clock() < end:
            if self._typed:
                text = self._typed.pop(0)
                self._set(transcript=text)

                return text

            self._typed_event.wait(0.2)
            self._typed_event.clear()

        return None

    @staticmethod
    def _strip_wake(text: str) -> str:
        text = (text or "").strip()
        woke, rest = split_wake_word(text, WAKE_WORDS)

        return rest if woke else text

    @staticmethod
    def _is_closer(goal: str) -> bool:
        lowered = " ".join(normalize(goal))

        return any(lowered == c or lowered.startswith(c + " ") for c in CLOSERS)

    # -- running the goal --------------------------------------------------------------------------------

    def _work(self, goal: str) -> None:
        self._set(state="working", hint="", steps=[], answer="", pending=None)
        job = self.submit(goal)
        self._job = job
        seen = 0

        while job.status == "running" and not self._closed_event.is_set():
            data = job.to_dict(seen)
            seen = data["event_count"]

            for event in data["events"]:
                if event["kind"] == "call":
                    self._set(steps=self.steps + [f"{event['tool']}"])

            if data["pending"]:
                self._ask_yes_no(job, data["pending"]["prompt"])

            time.sleep(0.15)

        summary = (job.summary or "Done.").strip()
        self._set(state="answer", answer=summary, pending=None, hint="")

        if self.speak_enabled and not self._closed_event.is_set():
            try:
                self.speak(summary)
            except Exception:
                pass

    def _job_pending(self) -> bool:
        return self.pending is not None and getattr(self, "_job", None) is not None

    def _answer_job(self, approve: bool) -> None:
        job = getattr(self, "_job", None)

        if job is not None and job.answer(approve):
            self._set(pending=None, hint="")

    def _ask_yes_no(self, job, prompt: str) -> None:
        """A hold inside the popup: Approve/Reject buttons, or say yes/no."""

        self._set(pending=prompt, hint="Say yes or no, or tap a button")
        end = self.clock() + 110

        while job.status == "running" and self.pending is not None and self.clock() < end and not self._closed_event.is_set():
            pcm = self.listen(4.0)

            if pcm:
                answer = parse_yes_no(self.transcribe(pcm))

                if answer is not None and self.pending is not None:
                    self._answer_job(answer)

                    return

    def _finish(self, _reason: str) -> None:
        self._set(state="closed", closed=True, hint="")
