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

import json
import re
import threading
import time

from riya.voice.assistant import normalize, parse_yes_no, split_wake_word
from riya.combiner import RollingSummary, merge_fallback
from riya.paths import riya_home
from riya.wake.barge import parse_barge
from riya.wake.intents import plain_error

CLOSERS = ("never mind", "nevermind", "cancel", "stop", "close", "that's all", "that is all", "thanks", "thank you", "go away", "dismiss",
           "bye", "goodbye", "bye bye", "ok bye", "okay bye", "see you", "good night")
CLOSER_ONLY = (r"(?:(?:ok|okay|alright|no|please|riya|ria|rhea) )*(?:close|stop|cancel(?: that| it| this)?|dismiss|never ?mind|go away|bye(?: bye)?|goodbye|see you|"
               r"good night|that's all|that is all|thanks|thank you|stop listening|go to sleep)"
               r"(?: (?:riya|ria|rhea|now|please|it|up|for now|listening|the popup|popup|this popup|assistant|thanks|thank you|ok|okay|bye|goodbye|that's all))*")
ACTION_START = (r"(?:open|close|play|pause|stop|start|launch|search|go|turn|set|show|take|switch|mute|unmute|increase|decrease|send|find|create|"
                r"make|delete|remove|minimi[sz]e|maximi[sz]e|scroll|click|type|press|new|reopen|refresh|reload|zoom|lock|next|previous|skip|quit|exit|kill)\b(?! (?:riya|ria|rhea|listening|now|it up|the popup|popup)\b)")
WAKE_WORDS = ["riya", "ria", "rhea", "hey riya"]
MIN_LOGPROB = -1.0
MAX_NO_SPEECH = 0.6
HEARD_SECONDS = 1.2
AGAIN = "Sorry, say that again?"
ONE_WORD_OK = {"mute", "unmute", "pause", "play", "resume", "next", "previous", "skip", "screenshot", "lock", "battery", "time", "date", "stop",
               "cancel", "yes", "no", "louder", "quieter", "thanks", "bye", "goodbye", "hello", "hi", "hey", "okay", "ok"}


STEP_WORDS = {"message.prepare": "Opening the chat", "message.send": "Sending the message", "message.discard": "Taking the message back", "web": "Searching the web", "search": "Searching", "fetch": "Reading a page", "screen": "Looking at the screen",
              "click": "Clicking", "type": "Typing", "volume": "Changing the volume", "battery": "Checking the battery",
              "media": "Controlling the music", "open": "Opening", "file": "Working with files", "memory": "Remembering",
              "run": "Running a command", "wifi": "Wi-Fi", "bluetooth": "Bluetooth", "app": "Working with apps",
              "brightness": "Checking the brightness", "disk": "Checking disk space", "system": "Checking this computer",
              "info": "Checking this computer", "process": "Checking running programs", "network": "Checking the network",
              "notify": "Sending a notification", "phone": "Using your phone", "remember": "Remembering", "recall": "Remembering"}


AGENT_CAP_SECONDS = 60.0
STILL_WORKING = "This is taking a while. I'll keep working on it and tell you when it's done."


def friendly_step(tool: str, arguments: dict | None = None) -> str:
    """os.media_control -> "Controlling the music" (falls back to the tool name in plain words)."""

    name = tool.split(".")[-1]
    arguments = arguments or {}

    if tool == "learn.note" and arguments.get("say"):
        return str(arguments["say"])[:90]

    if tool == "web.search" and arguments.get("query"):
        return f"Searching the web for {str(arguments['query'])[:60]}"

    if tool == "web.read" and arguments.get("url"):
        from urllib.parse import urlparse

        return f"Reading {(urlparse(str(arguments['url'])).hostname or 'a page').removeprefix('www.')}"

    for key, words in STEP_WORDS.items():
        if key in tool.lower():
            return words

    return name.replace("_", " ").capitalize()


FINISHED_SENTENCE = re.compile(r"^(.+?[.!?।])\s+", re.S)


def finished_sentences(text: str) -> tuple[list[str], str]:
    """Split streamed text into the sentences that are complete and the part still being written."""

    done = []

    while (m := FINISHED_SENTENCE.match(text)) is not None:
        done.append(m.group(1).strip())
        text = text[m.end():]

    return [d for d in done if d], text


class SentenceSpeaker:
    """Speaks sentences one after another in the background, so the next one is written while this one is said."""

    def __init__(self, speak):
        import queue

        self.speak = speak
        self.queue: queue.Queue = queue.Queue()
        self.thread = threading.Thread(target=self._run, daemon=True, name="riya-speak-stream")
        self.thread.start()

    def say(self, sentence: str) -> None:
        if sentence.strip():
            self.queue.put(sentence.strip())

    def _run(self) -> None:
        while (sentence := self.queue.get()) is not None:
            try:
                self.speak(sentence)
            except Exception:
                pass

    def finish(self, timeout: float = 120.0) -> None:
        self.queue.put(None)
        self.thread.join(timeout)

    def stop(self) -> None:
        while not self.queue.empty():
            try:
                self.queue.get_nowait()
            except Exception:
                break

        self.finish(5)


def _plain(text: str) -> str:
    return re.sub(r"[*_#`]+", "", re.sub(r"<think>.*?</think>", "", text or "", flags=re.S))


class _Question:
    """A one-shot spoken question, standing in for a job while it waits for approve / deny."""

    def __init__(self):
        self.status, self.result = "running", None

    def answer(self, approve: bool) -> bool:
        self.result, self.status = bool(approve), "done"

        return True

    def cancel(self) -> bool:
        return self.answer(False)


class PopupSession:
    def __init__(self, listen, transcribe, submit, speak, chime, open_view, fast=None, log=None, follow_up_seconds: float = 8.0,
                 speak_enabled: bool = True, busy=None, release=None, heard_seconds: float = HEARD_SECONDS, clock=time.monotonic,
                 translate=None, localize=None, notify=None, agent_cap: float = AGENT_CAP_SECONDS, wake_had_command=None,
                 stop_speaking=None, listen_short=None, combine=None, squeeze=None):
        self.listen = listen              # listen(timeout, cancel_event) -> pcm bytes (b'' if nobody spoke)
        self.wake_had_command = wake_had_command  # () -> True/False: words after "Riya" in the wake utterance (None = unknown)
        self.stop_speaking = stop_speaking or (lambda: None)
        self.listen_short = listen_short or listen  # listen_short(timeout, cancel): also catches a one-word command like "stop"
        self.notes: list[str] = []          # extra things said while a task runs ("also ...")
        self.combine = combine or merge_fallback   # combine(goal, summary, note) -> one updated instruction
        self.progress = RollingSummary(squeeze)     # what the running task has done so far (small, rolling)
        self.context = RollingSummary(squeeze)      # earlier turns of this chat, kept short and reused
        self._goal_now = ""
        self._folding: list[threading.Thread] = []
        self._barging = False               # the barge-in listener owns the microphone during a task
        self._restart: str | None = None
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
        self.translate = translate or (lambda text, language: text)   # request -> English (for matching)
        self.localize = localize or (lambda text, language: text)     # a fixed English reply -> the user's language
        self.notify = notify or (lambda title, text: None)            # desktop notification
        self.agent_cap = agent_cap
        self.language = "en"
        self._lock = threading.Lock()
        self._typed: list[str] = []
        self._recorded: list[bytes] = []    # a recording handed in (POST /api/popup/hear) instead of the microphone
        self._poke = threading.Event()      # set when typing arrives or the window is closed
        self._closed_event = threading.Event()
        self.reset()

    def reset(self) -> None:
        self.state = "idle"
        self.mode = "voice"
        self.transcript = ""
        self.steps: list[str] = []
        self.answer = ""
        self.partial = ""
        self.sources: list[str] = []
        self.pending: str | None = None
        self.hint = ""
        self.notes = []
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
                    "answer": self.answer, "partial": self.partial, "sources": list(self.sources), "language": self.language,
                    "pending": self.pending, "hint": self.hint, "closed": self.closed, "notes": list(self.notes)}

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

        try:
            self.stop_speaking()  # closing mid-answer stops the voice at once (it used to talk on, holding the session)
        except Exception:
            pass

    def _wait_closing(self, seconds: float = 3.0) -> None:
        """A session that is closing (closed, thread finishing) is let go before a new one starts, so what is typed
        or said next goes to the new one instead of being dropped by the old."""

        end = time.monotonic() + seconds

        while self.active and self.closed and time.monotonic() < end:
            time.sleep(0.05)

    # -- entry points --------------------------------------------------------------------------

    def start_voice(self, utterance: bytes | None = None, capture=None) -> bool:
        """The wake word was heard. `capture` keeps recording from that instant (see WakeService.follow_wake)."""

        self._wait_closing()

        if self.active:
            self.release(capture)

            return False

        self.active = True
        threading.Thread(target=self._run, args=("voice", utterance, capture), daemon=True, name="riya-popup-session").start()

        return True

    def start_recording(self, pcm: bytes) -> bool:
        """Answer a recording as if it had just been said after "Riya" (16 kHz mono 16-bit PCM)."""

        if self.active or not pcm:
            return False

        self._recorded = [pcm]

        return self.start_voice(None)

    def start_typed(self) -> bool:
        """Hotkey: open the popup with a text box."""

        self._wait_closing()

        if self.active:
            if self.closed:
                self._restart = "type"  # still closing (finishing a long answer): start again the moment it ends

            self.open_view("type")

            return False

        self.active = True
        threading.Thread(target=self._run, args=("type", None, None), daemon=True, name="riya-popup-session").start()

        return True

    # -- the conversation ---------------------------------------------------------------------------

    def _run(self, mode: str, utterance: bytes | None, capture, keep_typed: bool = False) -> None:
        self.busy(True)
        self._closed_event.clear()
        self._poke.clear()

        if not keep_typed:
            self._typed.clear()
        woke = self.clock()
        self._load_context()
        self._set(mode=mode, state="listening", transcript="", steps=[], answer="", partial="", sources=[], pending=None, closed=False,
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
                    self._say("Bye!", hold=0.6)

                    break

                self._handle(goal, meta)

                if self._closed_event.is_set() or not self.follow_up_seconds:
                    break

                self._set(state="listening", hint=f"Anything else? Closing in {int(self.follow_up_seconds)} s", transcript="")

            self._set(state="closed", closed=True, hint="")

        except Exception as error:
            self.log(event="error", error=f"{type(error).__name__}: {error}")
            self._set(answer=f"Something went wrong: {error}", state="answer")
            self._closed_event.wait(4)
            self._set(state="closed", closed=True, hint="")

        finally:
            self.release(capture)
            self.busy(False)
            restart, self._restart = self._restart, None

            if restart is not None:
                # a popup was opened while this one was still closing: it starts now, with whatever was typed into it
                threading.Thread(target=self._run, args=(restart, None, None, True), daemon=True, name="riya-popup-session").start()
            else:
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

            self._set(state="listening", hint="Listening..." if first else f"Anything else? Closing in {int(self.follow_up_seconds)} s")
            started = self.clock()
            speech_seconds = None

            if capture is not None:
                heard, audio = self._after_wake(capture)
                speech_seconds = round(capture.speech_seconds, 2)
            else:
                if not self._typed:
                    self._poke.clear()

                audio = self._recorded.pop(0) if self._recorded else self.listen(8.0 if first or attempt else self.follow_up_seconds, self._poke)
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
                    "language": heard.get("language") or "en",
                    "avg_logprob": heard.get("avg_logprob"), "no_speech_prob": heard.get("no_speech_prob"),
                    "wake_to_text": round(self.clock() - woke, 2), "raw": heard.get("text", "")}
            self._set(transcript=text or heard.get("text", ""))
            capture = None

            if not text:
                # only the wake word was said: wait for the command itself
                first = True
                self.log(event="wake-only", **meta)

                continue

            if self._is_closer(text):
                return text, meta  # "close", "stop", "bye": never "say that again"

            problem = self._doubt(text, heard)

            if problem:
                self.log(event="rejected", reason=problem, text=text, **meta)

                if source == "follow-up":
                    return None  # after an answer, unclear sound (a video, the room) just ends the conversation

                self._say(AGAIN, hold=0.3)

                continue

            return text, meta

        return None

    def _after_wake(self, capture):
        """Audio from the wake word on, and a transcript of it when we already have one.

        The wake utterance is read straight away. If it already holds a command ("Riya, set the
        volume to 30"), recording is told to stop after a short pause. If it is only the wake word,
        recording waits for the command to begin, because people pause after "Riya"."""

        # Did the wake utterance already hold a command? The wake listener knows (it heard words after
        # "Riya"), which saves a whole speech-model pass; without that hint, ask the speech model.
        said_more = self.wake_had_command() if self.wake_had_command is not None else None
        quick = None

        if said_more is None:
            quick = self.transcribe(bytes(capture.audio))
            said_more = len(normalize(self._strip_wake(quick.get("text", "")))) >= 2

        if said_more:
            capture.start_timeout = min(capture.start_timeout, capture.elapsed + 1.0)

        audio = capture.wait(cancel=self._poke)

        if quick is not None and not capture.heard and capture.any_speech < 0.15:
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

    LEADING_WAKE = re.compile(r"^\W*(?:(?:hey|hi|ok|okay|हे)\W+)?(?:(?:riya|riyah|ria|rhea|rya|reya)\b|रिया|रीया)[\W।]*", re.I)

    TRAILING_WAKE = re.compile(r"(?:\W+(?:riya|riyah|ria|rhea|rya|reya|रिया|रीया))+[\W।]*$", re.I)
    POLITE = re.compile(r"^(?:(?:hey|hi|ok|okay|please|so|um|uh|could you|can you|would you|will you|i want you to|i need you to)\W+)+", re.I)

    @classmethod
    def tidy(cls, text: str) -> str:
        """What the person asked, once: "Can you play music on YouTube? Can you play music on YouTube Riya? Riya."
        becomes "play music on YouTube" (the speech model sometimes repeats a sentence, and people add "Riya")."""

        seen, kept = set(), []

        for sentence in re.split(r"(?<=[.?!])\s+", (text or "").strip()):
            sentence = cls.TRAILING_WAKE.sub("", cls.LEADING_WAKE.sub("", sentence.strip(), count=1)).strip()
            sentence = cls.POLITE.sub("", sentence).strip()
            key = " ".join(normalize(sentence))

            if key and key not in seen:
                seen.add(key)
                kept.append(sentence.rstrip(".?! "))

        return ". ".join(kept)

    @classmethod
    def _strip_wake(cls, text: str) -> str:
        """Drop a leading "Riya" / "Hey Riya", keeping the rest exactly as heard (capital letters and all)."""

        text = cls.tidy(text) if text and len(normalize(text)) > 1 else (text or "").strip()
        cleaned = cls.LEADING_WAKE.sub("", text, count=1).strip()

        if cleaned != text:
            return cleaned

        woke, rest = split_wake_word(text, WAKE_WORDS)

        return rest if woke else text

    @staticmethod
    def _is_closer(goal: str) -> bool:
        words = normalize(goal)
        lowered = " ".join(words)

        if re.match(r"close (?:this|that|the|my|current|it)\b.*\bwindow\b|close (?:this|that|it)$|close the (?!popup|box|panel)\w+ window", lowered) and "popup" not in lowered:
            return False  # a request to close a window of the computer, not a goodbye

        clauses = [c.strip() for c in re.split(r"\b(?:and then|and also|and|then|also|after that)\b", lowered) if c.strip()]

        if clauses and all(PopupSession._bare_closer(c) for c in clauses):
            return True

        if any(re.match(ACTION_START, c) for c in clauses):
            return False  # "close chrome and open youtube", "stop the music": things to do, not goodbyes

        # "okay goodbye Riya, thank you" and the like: a short goodbye anywhere in a short sentence
        return len(words) <= 6 and bool(re.search(r"\b(bye|goodbye|good night|that's all|that is all|thank you|thanks|stop listening|go to sleep)\b", lowered))

    @staticmethod
    def _bare_closer(clause: str) -> bool:
        """ "close", "stop riya", "close it up thanks", "bye": nothing in it but ending the conversation."""

        return clause in CLOSERS or bool(re.fullmatch(CLOSER_ONLY, clause))

    # -- doing it ----------------------------------------------------------------------------------------

    def _say(self, text: str, hold: float = 0.0) -> None:
        text = self.localize(text, self.language) if self.language != "en" else text
        self._set(state="answer", answer=text, partial="", hint="")

        if self.speak_enabled:
            try:
                self.speak(text)
            except Exception:
                pass

        if hold:
            self._closed_event.wait(hold)

    def _handle(self, goal: str, meta: dict) -> None:
        started = self.clock()
        goal = self.tidy(goal) or goal  # typed requests get the same tidying as spoken ones
        language = meta.get("language") or "en"

        if meta.get("path_in") == "typed" or language == "en":
            from riya.wake.language import script_language

            language = script_language(goal) if language == "en" else language

        self.language = language
        self._set(state="working", hint="", steps=[], answer="", partial="", sources=[], pending=None, transcript=goal, language=language)
        english = self._english(goal, language)
        intent = self.fast(english)
        path = f"fast:{intent.name}" if intent else "agent"

        if self._confirm_heard(goal, changes=True if intent is None else intent.changes):
            goal = self._typed_goal() or goal  # a typed correction replaces what was heard
            english = self._english(goal, language)
            intent = self.fast(english)
            path = f"fast:{intent.name}" if intent else "agent"

        if self._closed_event.is_set():
            self.log(event="cancelled", text=goal, **meta)

            return

        ok, spoken = True, False

        if intent is not None and getattr(intent, "stream", None) is not None:
            try:
                summary, spoken = self._stream(intent.stream())

            except Exception as error:
                ok, summary = False, f"I could not do that. {plain_error(error)}"
                self._set(state="answer", answer=summary, partial="", hint="")

        elif intent is not None:
            try:
                summary = intent.run()

                if language != "en":
                    summary = self.localize(summary, language)

            except Exception as error:
                ok, summary = False, f"I could not do that. {plain_error(error)}"

            self._set(state="answer", answer=summary, hint="", pending=None)
        else:
            from riya.wake.language import reply_rule

            summary = self._run_agent(english if language == "en" else f"{english}\n({reply_rule(language)})")

        if self.speak_enabled and not spoken and not self._closed_event.is_set():
            try:
                self.speak(summary)
            except Exception:
                pass

        extra = {"english": english} if english != goal else {}

        if getattr(self, "_first_text", None) is not None and intent is not None and getattr(intent, "stream", None) is not None:
            extra["first_words_seconds"] = round(self._first_text - started, 2)  # how long until the answer started to appear
        self.log(event="turn", text=goal, path=path, ok=ok, answer=summary[:160], run_seconds=round(self.clock() - started, 2),
                 sources=list(self.sources), **extra, **{k: v for k, v in meta.items() if k != "language"}, language=language)
        self._remember_turn(goal, summary)

    # -- remembering the conversation across wakes -------------------------------------------------

    CHAT_GAP = 3 * 3600   # a wake within 3 hours continues the same conversation; older starts fresh

    def _chat_file(self):
        return riya_home() / "chat.json"

    def _load_context(self) -> None:
        """Carry the recent conversation into this wake, so "do it again", "yes I gave it" and the like have context."""

        self.context.clear()

        try:
            data = json.loads(self._chat_file().read_text(encoding="utf-8"))

            if time.time() - float(data.get("at", 0)) < self.CHAT_GAP:
                self.context.older = data.get("older", "")
                self.context.lines = list(data.get("lines", []))

        except Exception:
            pass

    def _save_context(self) -> None:
        try:
            self._chat_file().write_text(json.dumps({"at": time.time(), "older": self.context.older, "lines": self.context.lines[-12:]}),
                                         encoding="utf-8")

        except Exception:
            pass

    def _remember_turn(self, goal: str, answer: str) -> None:
        """Every exchange joins the running summary and is saved, so the next turn (even after the popup closes) has context."""

        goal, answer = (goal or "").strip(), (answer or "").strip()

        if goal:
            self.context.add(f"you: {goal[:120]} -> me: {answer[:120]}")
            self._save_context()

    def _english(self, goal: str, language: str) -> str:
        if language == "en":
            return goal

        self._set(hint="Understanding...")

        try:
            return self.translate(goal, language) or goal

        except Exception:
            return goal

    def _stream(self, events) -> tuple[str, bool]:
        """Show the answer as it is written and speak each sentence as soon as it is complete."""

        said, pending = "", ""
        self._first_text = None
        speaker = SentenceSpeaker(self.speak) if self.speak_enabled else None

        try:
            for kind, value in events:
                if self._closed_event.is_set():
                    break

                if kind == "step":
                    self._set(steps=self.steps + [value], hint=f"{value}...")
                elif kind == "sources":
                    self._set(sources=list(value))
                elif kind == "text":
                    if self._first_text is None and value.strip():
                        self._first_text = self.clock()

                    piece = _plain(value)
                    said += piece
                    pending += piece
                    done, pending = finished_sentences(pending)
                    self._set(partial=said.strip(), hint="")

                    for sentence in done:
                        speaker and speaker.say(sentence)

            if speaker is not None:
                if self._closed_event.is_set():
                    speaker.stop()
                else:
                    speaker.say(pending)
                    speaker.finish()

        except BaseException:
            if speaker is not None:
                speaker.stop()

            raise

        final = re.sub(r"\s+", " ", said).strip() or "Sorry, I don't have an answer for that."

        if not said.strip() and speaker is not None and not self._closed_event.is_set():
            speaker = None  # nothing was said yet: the caller speaks the apology

        self._set(state="answer", answer=final, partial="", hint="")

        return final, speaker is not None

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

    def _run_agent(self, goal: str, restarted: bool = False) -> str:
        shown = goal
        goal = self._with_context(goal)
        job = self.submit(goal)
        self._job = job
        seen = 0
        self.notes = []
        self.progress.clear()
        self._goal_now = shown
        self._folding = []
        stop = threading.Event()
        listener = threading.Thread(target=self._barge_loop, args=(job, stop), daemon=True, name="riya-barge-in")
        self._barging = True
        listener.start()

        started = self.clock()

        try:
            while job.status == "running" and not self._closed_event.is_set():
                data = job.to_dict(seen)
                seen = data["event_count"]

                for event in data["events"]:
                    if event["kind"] == "call":
                        step = friendly_step(event["tool"], event.get("arguments"))
                        self.progress.add(step)
                        self._set(steps=self.steps + [step])
                    elif event["kind"] == "result" and not event.get("ok", True):
                        self.progress.mark_failed()

                self._set(hint=f"Working on it... {int(self.clock() - started)} s  (Esc or say \"Riya stop\" to stop)", notes=list(self.notes))

                if data["pending"]:
                    self._ask_yes_no(job, data["pending"]["prompt"], speak=bool(data["pending"].get("speak")))

                if self.agent_cap and self.clock() - started > self.agent_cap and job.status == "running":
                    return self._hand_off(job, goal, seen)

                time.sleep(0.15)

        finally:
            stop.set()
            self._barging = False

        if self._closed_event.is_set() and job.status == "running":
            self._cancel_job(job)  # Esc: the task stops too, not just the window

        for thread in self._folding:
            thread.join(timeout=25)  # a note still being folded in is not lost

        summary = (job.summary or "Done.").strip()
        left = job.take_notes() if hasattr(job, "take_notes") else []

        if left and not restarted and job.status in ("done", "error") and not self._closed_event.is_set():
            # the task finished before the note could reach it: start again cleanly, with what was done as context
            self.log(event="combine-restart", instruction=left[-1][:200])
            self.progress.add(f"finished: {summary[:80]}")

            return self._run_agent(left[-1], restarted=True)

        self.log(event="summary", goal=shown[:100], progress=self.progress.text(300), notes=len(self.notes), status=job.status)

        if job.status != "cancelled":
            self.context.add(f"asked: {shown[:70]} -> {summary[:80]}")

        self._set(state="answer", answer=summary, pending=None, hint="")

        return summary

    def _with_context(self, goal: str) -> str:
        """Follow-up turns of one chat start from a short summary of the earlier ones, so the working context stays small."""

        earlier = self.context.text(400) if self.context else ""

        return f"{goal}\n(Earlier in this chat: {earlier})" if earlier else goal

    # -- speaking over a running task -------------------------------------------------------

    def _cancel_job(self, job) -> None:
        cancel = getattr(job, "cancel", None)

        if cancel is not None:
            cancel()
        else:
            self._closed_event.set()  # a job that cannot be cancelled: leave it, close the window

        try:
            self.stop_speaking()
        except Exception:
            pass

    def _fold_note(self, job, note: str) -> None:
        """The third unit: goal + what is done so far + the new note -> one updated instruction for the running task."""

        try:
            summary = self.progress.text(500)
            instruction = self.combine(self._goal_now, summary, note)

        except Exception:
            summary, instruction = "", merge_fallback(self._goal_now, "", note)

        add = getattr(job, "add_note", None)

        if add is not None:
            add(instruction)

        self.log(event="combine", note=note[:120], progress=summary[:200], instruction=instruction[:240])

    def _barge_loop(self, job, stop: threading.Event) -> None:
        """While a task runs, keep listening for "stop", "approve", "deny" or "also ..." and act at once."""

        while job.status == "running" and not stop.is_set() and not self._closed_event.is_set():
            try:
                pcm = self.listen_short(3.0, stop)

                if not pcm or stop.is_set():
                    time.sleep(0.05)

                    continue

                text = self.transcribe(pcm).get("text", "")
                self._barge_command(job, text)

            except Exception as error:
                self.log(event="barge-error", error=str(error)[:120])
                time.sleep(0.5)

    def _barge_command(self, job, text: str) -> str:
        kind, argument = parse_barge(text, pending=self.pending is not None)

        if not kind:
            return ""

        self.log(event="barge", heard=text, command=kind, argument=argument)

        if kind == "stop":
            self._cancel_job(job)
            self._set(state="answer", answer="Stopped.", pending=None, hint="")
        elif kind == "approve":
            self._answer_job(True)
        elif kind == "deny":
            self._answer_job(False)
        elif kind == "note":
            self.notes.append(argument)
            self._set(notes=list(self.notes))
            fold = threading.Thread(target=self._fold_note, args=(job, argument), daemon=True, name="riya-combine")
            self._folding.append(fold)
            fold.start()

        return kind

    def _hand_off(self, job, goal: str, seen: int) -> str:
        """Past the time cap: say so plainly, keep the job running, and report when it finishes."""

        message = self.localize(STILL_WORKING, self.language) if self.language != "en" else STILL_WORKING
        self._set(state="answer", answer=message, pending=None, hint="")
        self.log(event="handoff", text=goal, after_seconds=round(self.agent_cap))
        threading.Thread(target=self._finish_in_background, args=(job, goal, seen), daemon=True, name="riya-background-job").start()

        return message

    def _finish_in_background(self, job, goal: str, seen: int, poll: float = 0.5) -> None:
        started, asked = self.clock(), False

        while job.status == "running":
            data = job.to_dict(seen)
            seen = data["event_count"]

            if data["pending"] and not asked:
                asked = True
                self.notify("Riya needs your OK", f"{data['pending']['prompt']}  (open Riya to answer)")

            time.sleep(poll)

        summary = (job.summary or "Done.").strip()
        self.notify("Riya finished", f"{goal.splitlines()[0][:60]}: {summary[:200]}")

        if self.speak_enabled and not self.active:
            try:
                self.speak(summary)
            except Exception:
                pass

        self.log(event="background-done", text=goal, answer=summary[:160], run_seconds=round(self.clock() - started + self.agent_cap, 2))

    def _job_pending(self) -> bool:
        return self.pending is not None and self._job is not None

    def _answer_job(self, approve: bool) -> None:
        if self._job is not None and self._job.answer(approve):
            self._set(pending=None, hint="")

    def ask_voice(self, prompt: str, timeout: float = 45.0) -> bool:
        """Ask out loud and wait for a spoken (or tapped) approve / deny. No answer in time means no."""

        question = _Question()
        previous, self._job = self._job, question
        stop = threading.Event()
        self._set(pending=prompt, hint="Say approve or deny, or tap a button")
        self._speak_prompt(prompt)
        listener = threading.Thread(target=self._barge_loop, args=(question, stop), daemon=True, name="riya-ask-voice")
        was, self._barging = self._barging, True
        listener.start()
        end = self.clock() + timeout

        try:
            while question.status == "running" and self.clock() < end and not self._closed_event.is_set():
                time.sleep(0.1)

        finally:
            stop.set()
            self._barging = was
            self._job = previous
            self._set(pending=None, hint="")

        self.log(event="asked", prompt=prompt[:120], answer=question.result)

        return bool(question.result)

    def _speak_prompt(self, prompt: str) -> None:
        if self.speak_enabled:
            try:
                self.speak(prompt)
            except Exception:
                pass

    def _ask_yes_no(self, job, prompt: str, speak: bool = False) -> None:
        """A hold inside the popup: Approve/Reject buttons, or say yes/no."""

        self._set(pending=prompt, hint="Say approve or deny, or tap a button")

        if speak:
            self._speak_prompt(prompt)  # hands-free mode: the question is read out, the answer is spoken too
        end = self.clock() + 110

        while job.status == "running" and self.pending is not None and self.clock() < end and not self._closed_event.is_set():
            if self._barging:
                time.sleep(0.15)  # the barge-in listener hears "approve" / "deny" and answers

                if job.to_dict(10 ** 9)["pending"] is None:
                    self._set(pending=None, hint="")  # the question timed out on the job's side

                continue

            pcm = self.listen(4.0, self._poke)

            if pcm:
                answer = parse_yes_no(self.transcribe(pcm).get("text", ""))

                if answer is not None and self.pending is not None:
                    self._answer_job(answer)

                    return
