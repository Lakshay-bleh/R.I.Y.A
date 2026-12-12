"""The popup session: what happens between "Riya" and the popup closing.

This is the logic only (no windows): a state machine the popup polls (snapshot())
and sends clicks and typing to (act()). Everything it needs from outside
(microphone capture, speech recognition, intents, the AI agent, speaking, the
chime, opening the window, logging) is injected, so it is tested with fakes.

    listening -> thinking -> heard -> working -> answer -> (follow-up) listening ... -> closed

Rules it enforces:
  * never act on a fragment: fewer than two words, or a low-confidence guess, is
    answered with "Sorry, say that again?" instead of being run;
  * anything that changes something is shown as "I heard: ..." for a moment first,
    so Esc, a click, or typing a correction can stop it;
  * common commands take the fast path (no language model); the rest go to the agent.
"""

from __future__ import annotations

import re
import threading
import time

from riya.voice.assistant import normalize, parse_yes_no, split_wake_word

CLOSERS = ("never mind", "nevermind", "cancel", "stop", "close", "that's all", "that is all", "thanks", "thank you", "go away", "dismiss",
           "bye", "goodbye", "bye bye", "ok bye", "okay bye", "see you", "good night")
WAKE_WORDS = ["riya", "ria", "rhea", "hey riya"]
MIN_LOGPROB = -1.0
MAX_NO_SPEECH = 0.6
HEARD_SECONDS = 1.2
AGAIN = "Sorry, say that again?"
ONE_WORD_OK = {"mute", "unmute", "pause", "play", "resume", "next", "previous", "skip", "screenshot", "lock", "battery", "time", "date", "stop",
               "cancel", "yes", "no", "louder", "quieter", "thanks", "bye", "goodbye", "hello", "hi", "hey", "okay", "ok"}


class PopupSession:
    def __init__(self, listen, transcribe, submit, speak, chime, open_view, fast=None, log=None, follow_up_seconds: float = 8.0,
                 speak_enabled: bool = True, busy=None, release=None, heard_seconds: float = HEARD_SECONDS, clock=time.monotonic):
        self.listen = listen              # listen(timeout, cancel_event) -> pcm bytes (b'' if nobody spoke)
        self.transcribe = transcribe      # transcribe(pcm) -> {"text", "avg_logprob", "no_speech_prob", "seconds"}
        self.submit = submit              # submit(goal) -> job (status, summary, to_dict(), answer())
        self.speak = speak                # speak(text), blocking
        self.chime = chime
        self.open_view = open_view        # open_view(mode)
        self.fast = fast or (lambda goal: None)  # fast(goal) -> Intent with .run(), .changes, .name, .heard
        self.log = log or (lambda **fields: None)
        self.follow_up_seconds = follow_up_seconds
        self.speak_enabled = speak_enabled
        self.busy = busy or (lambda value: None)
        self.release = release or (lambda capture=None: None)
        self.heard_seconds = heard_seconds
        self.clock = clock
        self._lock = threading.Lock()
        self._typed: list[str] = []
        self._poke = threading.Event()      # set when typing arrives or the window is closed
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
            self._poke.set()

            return True

        if action in ("approve", "reject") and self._job_pending():
            self._answer_job(action == "approve")

            return True

        return False

    def close(self) -> None:
        self._closed_event.set()
        self._poke.set()
        self._set(closed=True, state="closed")

    # -- entry points --------------------------------------------------------------------------

    def start_voice(self, utterance: bytes | None = None, capture=None) -> bool:
        """The wake word was heard. `capture` keeps recording from that instant (see WakeService.follow_wake)."""

        if self.active:
            self.release(capture)

            return False

        self.active = True
        threading.Thread(target=self._run, args=("voice", utterance, capture), daemon=True, name="riya-popup-session").start()

        return True

    def start_typed(self) -> bool:
        """Hotkey: open the popup with a text box."""

        if self.active:
            self.open_view("type")

            return False

        self.active = True
        threading.Thread(target=self._run, args=("type", None, None), daemon=True, name="riya-popup-session").start()

        return True

    # -- the conversation ---------------------------------------------------------------------------

    def _run(self, mode: str, utterance: bytes | None, capture) -> None:
        self.busy(True)
        self._closed_event.clear()
        self._poke.clear()
        self._typed.clear()
        woke = self.clock()
        self._set(mode=mode, state="listening", transcript="", steps=[], answer="", pending=None, closed=False,
                  hint="Listening..." if mode == "voice" else "Type what you want and press Enter")

        try:
            if mode == "voice":
                threading.Thread(target=self.chime, daemon=True, name="riya-chime").start()  # never delays recording

            self.open_view(mode)
            first = True

            while not self._closed_event.is_set():
                turn = self._next_turn(mode, first, capture if first else None, woke)
                first = False

                if turn is None:
                    break

                goal, meta = turn

                if self._is_closer(goal):
                    break

                self._handle(goal, meta)

                if self._closed_event.is_set() or not self.follow_up_seconds:
                    break

                self._set(state="listening", hint="Listening for a follow-up...", transcript="")

            self._set(state="closed", closed=True, hint="")

        except Exception as error:
            self.log(event="error", error=f"{type(error).__name__}: {error}")
            self._set(answer=f"Something went wrong: {error}", state="answer")
            self._closed_event.wait(4)
            self._set(state="closed", closed=True, hint="")

        finally:
            self.release(capture)
            self.busy(False)
            self.active = False

    # -- getting a goal -----------------------------------------------------------------------------

    def _typed_goal(self) -> str | None:
        return self._typed.pop(0) if self._typed else None

    def _next_turn(self, mode: str, first: bool, capture, woke: float):
        """One thing the user wants: (goal, meta) or None when there is nothing more to do."""

        if mode == "type" or self._typed:
            text = self._wait_typed(60 if first else 30)

            return (text, {"path_in": "typed"}) if text else None

        source = "wake" if capture is not None else "follow-up"

        for attempt in range(3):
            if self._closed_event.is_set():
                return None

            self._set(state="listening", hint="Listening..." if first else "Listening for a follow-up...")
            started = self.clock()
            speech_seconds = None

            if capture is not None:
                heard, audio = self._after_wake(capture)
                speech_seconds = round(capture.speech_seconds, 2)
            else:
                if not self._typed:
                    self._poke.clear()

                audio = self.listen(8.0 if first or attempt else self.follow_up_seconds, self._poke)
                heard = None

            if self._typed:
                text = self._typed_goal()

                return (text, {"path_in": "typed"}) if text else None

            if not audio:
                if first:
                    self._say("I did not hear anything.", hold=2.0)

                return None

            if heard is None:
                self._set(state="thinking", hint="Understanding...")
                heard = self.transcribe(audio)

            text = self._strip_wake(heard.get("text", ""))
            meta = {"path_in": source, "stt_seconds": round(self.clock() - started, 2), "speech_seconds": speech_seconds,
                    "avg_logprob": heard.get("avg_logprob"), "no_speech_prob": heard.get("no_speech_prob"),
                    "wake_to_text": round(self.clock() - woke, 2), "raw": heard.get("text", "")}
            self._set(transcript=text or heard.get("text", ""))
            capture = None

            if not text:
                # only the wake word was said: wait for the command itself
                first = True
                self.log(event="wake-only", **meta)

                continue

            problem = self._doubt(text, heard)

            if problem:
                self.log(event="rejected", reason=problem, text=text, **meta)
                self._say(AGAIN, hold=0.3)

                continue

            return text, meta

        return None

    def _after_wake(self, capture):
        """Audio from the wake word on, and a transcript of it when we already have one.

        The wake utterance is read straight away. If it already holds a command ("Riya, set the
        volume to 30"), recording is told to stop after a short pause. If it is only the wake word,
        recording waits for the command to begin, because people pause after "Riya"."""

        quick = self.transcribe(bytes(capture.audio))

        if len(normalize(self._strip_wake(quick.get("text", "")))) >= 2:
            capture.start_timeout = min(capture.start_timeout, capture.elapsed + 1.0)

        audio = capture.wait(cancel=self._poke)

        if not capture.heard and capture.any_speech < 0.15:
            return quick, audio  # nothing was added after the wake utterance: the first reading stands

        self._set(state="thinking", hint="Understanding...")

        return None, audio

    @staticmethod
    def _doubt(text: str, heard: dict) -> str:
        """Why this transcript should not be acted on, or '' when it is fine."""

        words = normalize(text)

        if len(words) < 2 and (len(words) == 0 or words[0] not in ONE_WORD_OK):
            return "fragment"

        if heard.get("avg_logprob") is not None and heard["avg_logprob"] < MIN_LOGPROB:
            return "low confidence"

        if heard.get("no_speech_prob") is not None and heard["no_speech_prob"] > MAX_NO_SPEECH:
            return "probably not speech"

        return ""

    def _wait_typed(self, timeout: float) -> str | None:
        end = self.clock() + timeout

        while not self._closed_event.is_set() and self.clock() < end:
            text = self._typed_goal()

            if text:
                self._set(transcript=text)

                return text

            self._poke.wait(0.2)
            self._poke.clear()

        return None

    LEADING_WAKE = re.compile(r"^\W*(?:(?:hey|hi|ok|okay)\W+)?(?:riya|riyah|ria|rhea|rya|reya)\b\W*", re.I)

    @classmethod
    def _strip_wake(cls, text: str) -> str:
        """Drop a leading "Riya" / "Hey Riya", keeping the rest exactly as heard (capital letters and all)."""

        text = (text or "").strip()
        cleaned = cls.LEADING_WAKE.sub("", text, count=1).strip()

        if cleaned != text:
            return cleaned

        woke, rest = split_wake_word(text, WAKE_WORDS)

        return rest if woke else text

    @staticmethod
    def _is_closer(goal: str) -> bool:
        lowered = " ".join(normalize(goal))

        return any(lowered == c or lowered.startswith(c + " ") for c in CLOSERS)

    # -- doing it ----------------------------------------------------------------------------------------

    def _say(self, text: str, hold: float = 0.0) -> None:
        self._set(state="answer", answer=text, hint="")

        if self.speak_enabled:
            try:
                self.speak(text)
            except Exception:
                pass

        if hold:
            self._closed_event.wait(hold)

    def _handle(self, goal: str, meta: dict) -> None:
        started = self.clock()
        self._set(state="working", hint="", steps=[], answer="", pending=None, transcript=goal)
        intent = self.fast(goal)
        path = f"fast:{intent.name}" if intent else "agent"

        if self._confirm_heard(goal, changes=True if intent is None else intent.changes):
            goal = self._typed_goal() or goal  # a typed correction replaces what was heard
            intent = self.fast(goal)
            path = f"fast:{intent.name}" if intent else "agent"

        if self._closed_event.is_set():
            self.log(event="cancelled", text=goal, **meta)

            return

        ok = True

        if intent is not None:
            try:
                summary = intent.run()

            except Exception as error:
                ok, summary = False, f"I could not do that: {error}"

            self._set(state="answer", answer=summary, hint="", pending=None)
        else:
            summary = self._run_agent(goal)

        if self.speak_enabled and not self._closed_event.is_set():
            try:
                self.speak(summary)
            except Exception:
                pass

        self.log(event="turn", text=goal, path=path, ok=ok, answer=summary[:160], run_seconds=round(self.clock() - started, 2), **meta)

    def _confirm_heard(self, goal: str, changes: bool) -> bool:
        """Show "I heard: ..." for a moment before something changes. True if a typed correction arrived."""

        if not changes or not self.heard_seconds:
            return False

        self._set(state="heard", transcript=goal, hint=f"I heard: {goal}")
        end = self.clock() + self.heard_seconds

        while self.clock() < end and not self._closed_event.is_set():
            if self._typed:
                return True

            self._poke.wait(0.05)
            self._poke.clear()

        return bool(self._typed)

    def _run_agent(self, goal: str) -> str:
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

        return summary

    def _job_pending(self) -> bool:
        return self.pending is not None and self._job is not None

    def _answer_job(self, approve: bool) -> None:
        if self._job is not None and self._job.answer(approve):
            self._set(pending=None, hint="")

    def _ask_yes_no(self, job, prompt: str) -> None:
        """A hold inside the popup: Approve/Reject buttons, or say yes/no."""

        self._set(pending=prompt, hint="Say yes or no, or tap a button")
        end = self.clock() + 110

        while job.status == "running" and self.pending is not None and self.clock() < end and not self._closed_event.is_set():
            pcm = self.listen(4.0, self._poke)

            if pcm:
                answer = parse_yes_no(self.transcribe(pcm).get("text", ""))

                if answer is not None and self.pending is not None:
                    self._answer_job(answer)

                    return
