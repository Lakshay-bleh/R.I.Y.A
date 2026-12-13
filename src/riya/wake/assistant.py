"""Wires the wake word, the popup session and the window together inside the daemon."""

from __future__ import annotations

import sys
import re
import threading

from riya.wake import config
from riya.wake.chime import play_chime
from riya.wake.launcher import ViewHost
from riya.wake.service import WakeService, WakeUnavailable
from riya.wake.session import PopupSession
from riya.wake.voicelog import log_turn


def _stop_speaking() -> None:
    from riya.voice.tts import stop_all

    stop_all()


class Assistant:
    def __init__(self, state, wake: WakeService | None = None, views: ViewHost | None = None, stt=None, speaker=None,
                 chime=play_chime, logger=log_turn):
        self.state = state
        self.wake = wake or WakeService(self.on_wake)
        self.wake.on_wake = self.on_wake
        self.wake.verifier = self.verify_wake
        self.views = views or ViewHost()
        self._stt, self._speaker = stt, speaker
        self._stt_lock = threading.Lock()
        from riya.wake.brain import Brain
        from riya.wake.chat import QuickChat
        from riya.wake.language import Translator
        from riya.wake.learn import Memories

        self.quick_chat = QuickChat()
        self.memories = Memories()
        self.translator = Translator(self.quick_chat)
        from riya.combiner import Combiner

        self.combiner = Combiner()
        self.brain = Brain(self.quick_chat, self.memories, localize=self.translator.to_language)
        self._voice_downloads: set[str] = set()
        self.error = ""
        self.hotkey = None
        settings = config.load()
        self.session = PopupSession(
            listen=lambda timeout, cancel=None: self.wake.capture(start_timeout=timeout, cancel=cancel),
            combine=self.combiner.merge,
            squeeze=self.combiner.squeeze,
            listen_short=lambda timeout, cancel=None: self.wake.capture(start_timeout=timeout, silence=0.7, max_seconds=8.0, cancel=cancel, min_speech=0.25),
            transcribe=self.transcribe,
            submit=lambda goal: state.submit(goal, False, True, source="popup", fast=True),
            speak=self.say,
            chime=(chime if settings["chime"] else (lambda: None)),
            open_view=self.views.open,
            fast=self.match_fast,
            log=logger,
            follow_up_seconds=float(settings["follow_up_seconds"]),
            speak_enabled=bool(settings["speak"]),
            busy=self.wake.busy,
            release=self.wake.release,
            wake_had_command=self.wake_had_command,
            stop_speaking=_stop_speaking,
            translate=self.translator.to_english,
            localize=self.translator.to_language,
            notify=self.notify,
        )

    # -- the fast path -----------------------------------------------------------------------

    def match_fast(self, goal: str):
        """An intent bound to this daemon's tools, or None (then the agent handles it).

        `goal` is in English (the session translates other languages first); answers are given in
        the language the request was made in (self.session.language)."""

        from riya.wake.brain import needs_web
        from riya.wake.chat import is_question, looks_like_task, small_talk
        from riya.wake.intents import Intent, match, match_steps
        from riya.wake.learn import learn_intent

        language = getattr(self.session, "language", "en") or "en"
        mode = self.autonomy_switch(goal)

        if mode is not None:
            return mode

        learned = learn_intent(goal, self.memories)

        if learned is not None:
            return learned

        from riya.wake.app_intent import app_intent
        from riya.wake.message_intent import message_intent

        found = message_intent(goal) or match_steps(goal) or match(goal) or app_intent(goal)  # "close chrome and open youtube": each known step, in order

        if found is not None and found.name == "search" and not re.search(r"\bgoogle\b|\bbrowser\b", goal, re.I):
            found = None  # "search for X": answered by voice from the web, not a browser tab

        if found is None:
            reply = small_talk(goal)

            if reply is not None:
                return Intent("chat", lambda: reply)  # the popup calls run() with no arguments

            try:
                known = self.memories.direct_answer(goal)
            except Exception:
                known = None

            if known:
                return Intent("remembered", lambda: known)

            if is_question(goal) or (needs_web(goal) and not looks_like_task(goal)) or self._about_me(goal):
                return self.answer_intent(goal, language)

            return None

        run_one = found.run
        runner = self._fast_runner
        found.run = lambda: run_one(runner)

        return found

    AUTO_WORDS = re.compile(
        r"\b(?:work on your own|work by yourself|work independently|be autonomous|go autonomous|hands[- ]free mode|"
        r"stop asking me (?:to approve|for (?:approval|permission))|don'?t ask me (?:to approve|for (?:approval|permission))|do it without asking)\b", re.I)
    ASK_WORDS = re.compile(
        r"\b(?:ask me first|check with me|check with me first|ask before (?:you )?(?:do|doing|act)|ask for permission|ask me to approve|stop working on your own|"
        r"stop being autonomous)\b", re.I)

    def autonomy_switch(self, goal: str):
        """"work on your own" / "ask me first": switches hands-free mode and says which mode it is in."""

        from riya.wake.intents import Intent

        if self.AUTO_WORDS.search(goal):
            target = "auto"
        elif self.ASK_WORDS.search(goal):
            target = "ask"
        else:
            return None

        def run():
            config.save(autonomy=target)

            if target == "auto":
                return ("Okay, I will work on my own. Anything that cannot be undone, like deleting for good, sending, paying or shutting down, "
                        "still needs you to say approve.")

            return "Okay, I will ask you before I change anything."

        return Intent("autonomy", run)

    def _fast_runner(self, tool: str, arguments: dict):
        """Runs a quick command. In hands-free mode an irreversible one waits for a spoken approve first."""

        if tool == "message.send":
            # a message cannot be taken back: always say who gets what and wait for approve, except in hands-free mode
            # when the name on the screen matched the one asked for word for word and no other chat matched
            auto = config.load().get("autonomy") == "auto"

            if not (auto and arguments.get("exact")):
                from riya.messaging import SERVICES

                name = SERVICES.get(arguments.get("service", "whatsapp"))
                where = name.name if name else "chat"
                prompt = f"Send \"{str(arguments.get('text', ''))[:140]}\" to {arguments.get('chat', 'them')} on {where}? Say approve to send."

                if not self.session.ask_voice(prompt):
                    raise RuntimeError("You did not approve it, so I did not send it")

        elif config.load().get("autonomy") == "auto":
            from riya.autonomy import classify, describe

            found = self.state.tool_service().get_tool(tool)

            if found is not None and classify(found, arguments) == "catastrophic":
                plain = describe(tool, arguments).rsplit(" [", 1)[0]

                if not self.session.ask_voice(f"About to {plain}. Say approve to go ahead."):
                    raise RuntimeError("You did not approve it, so I did not do it")

        return self.state.run_tool(tool, arguments, "popup", True)

    def answer_intent(self, goal: str, language: str = "en"):
        """A question: recalled facts, the web when needed, and the answer streamed as it is written."""

        from riya.wake.intents import Intent

        context = ""
        session = getattr(self, "session", None)

        if session is not None and getattr(session, "context", None):
            context = session.context.text(400)

        def stream():
            return self.brain.answer(goal, language, context=context)

        def run():
            return "".join(value for kind, value in stream() if kind == "text").strip()

        intent = Intent("answer", run)
        intent.stream = stream

        return intent

    def _about_me(self, goal: str) -> bool:
        """ "what is my favourite colour": a question about the user that a saved fact answers."""

        if not re.search(r"\b(?:my|me|i)\b", goal, re.I) or not re.match(r"^\s*(?:what|who|where|when|which|how|do|does|did|is|am|tell)\b", goal, re.I):
            return False

        try:
            return bool(self.memories.recall(goal, 1))

        except Exception:
            return False

    # -- speech in and out --------------------------------------------------------------

    def transcribe(self, pcm: bytes, english: bool = False) -> dict:
        """Text plus how sure the recogniser was (so a guess is never acted on), and the language spoken."""

        with self._stt_lock:
            if self._stt is None:
                try:
                    from riya.voice.stt import FasterWhisperSTT

                    settings = config.load()
                    self._stt = FasterWhisperSTT(config.command_model(settings), languages=settings["languages"])

                except ImportError:
                    from riya.voice.stt import select_stt

                    self._stt = select_stt()

        if english and getattr(self._stt, "model", None) is not None and hasattr(self._stt, "transcribe_detailed"):
            from riya.voice.stt import transcribe_with_details

            return transcribe_with_details(self._stt.model, pcm, languages="en")

        detailed = getattr(self._stt, "transcribe_detailed", None)

        if detailed is not None:
            return detailed(pcm)

        return {"text": self._stt.transcribe(pcm).strip(), "avg_logprob": None, "no_speech_prob": None, "seconds": len(pcm) / 32000}

    def say(self, text: str) -> None:
        if self._speaker is None:
            from riya.voice.tts import TextToSpeech

            self._speaker = TextToSpeech()

        language = getattr(self.session, "language", "en") or "en"
        # Do not let the microphone hear RIYA's own voice.
        self.wake.mute_for(max(2.0, len(text) / 12))

        try:
            if language == "en":
                self._speaker.speak(text)
            else:
                self._speaker.speak(text, language=language)

        except Exception:
            if language == "en":
                raise

            self.fetch_voice(language)  # no voice for this language yet: the answer is shown, and the voice is fetched

        finally:
            self.wake.mute_for(0.6)

    def fetch_voice(self, language: str) -> None:
        """Download a Piper voice for a language the first time it is needed (in the background)."""

        if language in self._voice_downloads:
            return

        self._voice_downloads.add(language)

        def fetch():
            from riya.local.languages import download_voice, voice_for

            choice = voice_for(language)

            if choice is None:
                return

            self.notify("Riya", f"Getting a {choice['language']} voice ({choice['mb']} MB) so I can speak it.")

            try:
                download_voice(choice)

            except Exception as error:
                self.notify("Riya", f"Could not get the {choice['language']} voice: {error}")

        threading.Thread(target=fetch, daemon=True, name="riya-voice-download").start()

    @staticmethod
    def notify(title: str, text: str) -> None:
        try:
            from riya.osctl import get_backend

            get_backend().notify(title, text)

        except Exception:
            pass

    # -- events ---------------------------------------------------------------------------

    def on_wake(self, utterance: bytes, capture=None) -> None:
        self.session.start_voice(utterance, capture)

    def open_popup(self, mode: str = "type") -> bool:
        if mode == "voice":
            return self.session.start_voice(None)

        return self.session.start_typed()

    WAKE_START = re.compile(r"^\W*(?:(?:hey|hi|ok|okay)\W+)?(?:riya|riyah|ria|rhea|rya|reya|reeya|ree ya|riyaa)\b", re.I)

    def verify_wake(self, pcm: bytes) -> bool:
        """Second opinion on a possible "Riya" (see WakeDetector): did the full speech model hear it?"""

        return bool(self.WAKE_START.match(self.transcribe(pcm, english=True).get("text", "")))

    def wake_had_command(self):
        """True when the wake listener heard words after "Riya" (a command in the same breath), False when it
        heard only the wake word, None when it cannot tell (then the session asks the speech model)."""

        detector = getattr(self.wake, "detector", None)
        hit = getattr(detector, "last_hit", None) or {}
        words = [w for w, _conf in hit.get("words", [])]

        if not words:
            return None

        from riya.wake.detector import GREETING, LOOKALIKES, TARGETS

        return any(w not in TARGETS and w not in GREETING and w not in LOOKALIKES for w in words)

    def warm_up(self) -> None:
        """Load the speech model now, so the first "Riya" is not slow."""

        try:
            self.transcribe(b"\0\0" * 8000)

        except Exception:
            pass

        self.quick_chat.warm()  # and the small answer model, so the first question is quick too

    def start(self) -> None:
        settings = config.load()
        threading.Thread(target=self.warm_up, daemon=True, name="riya-stt-warmup").start()

        self.start_app_watch()

        if settings["enabled"]:
            try:
                self.wake.start()

            except WakeUnavailable as error:
                self.error = str(error)

            except Exception as error:
                self.error = f"{type(error).__name__}: {error}"

        if sys.platform in ("win32", "darwin"):
            try:
                from riya.wake.hotkey import register_global

                self.hotkey = register_global(settings["popup_hotkey"], lambda: self.open_popup("type"))

            except Exception as error:
                self.error = self.error or f"hotkey: {error}"

    def start_app_watch(self) -> None:
        """Learn tools for software as it gets installed, and say so (a notification and a line in the voice log)."""

        try:
            from riya.apptools.watch import AppWatcher

            def announce(text: str) -> None:
                from riya.wake.voicelog import log_turn

                self.notify("Riya", text)
                log_turn(event="app-learned", text=text)

            self.app_watcher = AppWatcher(announce)
            self.app_watcher.start()

        except Exception as error:
            self.error = self.error or f"app watch: {error}"

    def stop(self) -> None:
        watcher = getattr(self, "app_watcher", None)

        if watcher is not None:
            watcher.stop()

        self.wake.stop()
        self.views.close()

        if self.hotkey is not None:
            try:
                self.hotkey.stop()
            except Exception:
                pass

    def status(self) -> dict:
        info = self.wake.status()
        info["error"] = info.get("error") or self.error
        info["popup"] = {"active": self.session.active, "view_error": self.views.error}

        return info
