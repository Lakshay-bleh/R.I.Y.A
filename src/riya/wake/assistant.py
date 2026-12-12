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
        from riya.wake.chat import QuickChat

        self.quick_chat = QuickChat()
        self.error = ""
        self.hotkey = None
        settings = config.load()
        self.session = PopupSession(
            listen=lambda timeout, cancel=None: self.wake.capture(start_timeout=timeout, cancel=cancel),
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
        )

    # -- the fast path -----------------------------------------------------------------------

    def match_fast(self, goal: str):
        """An intent bound to this daemon's tools, or None (then the agent handles it)."""

        from riya.wake.chat import is_question, small_talk
        from riya.wake.intents import Intent, match

        found = match(goal)

        if found is None:
            reply = small_talk(goal)

            if reply is not None:
                return Intent("chat", lambda: reply)  # the popup calls run() with no arguments

            if is_question(goal):
                return Intent("answer", lambda: self.quick_chat.answer(goal))

            return None

        run_one = found.run
        runner = lambda tool, args: self.state.run_tool(tool, args, "popup", True)
        found.run = lambda: run_one(runner)

        return found

    # -- speech in and out --------------------------------------------------------------

    def transcribe(self, pcm: bytes) -> dict:
        """Text plus how sure the recogniser was (so a guess is never acted on)."""

        with self._stt_lock:
            if self._stt is None:
                try:
                    from riya.voice.stt import FasterWhisperSTT

                    self._stt = FasterWhisperSTT(config.load()["stt_model"])

                except ImportError:
                    from riya.voice.stt import select_stt

                    self._stt = select_stt()

        detailed = getattr(self._stt, "transcribe_detailed", None)

        if detailed is not None:
            return detailed(pcm)

        return {"text": self._stt.transcribe(pcm).strip(), "avg_logprob": None, "no_speech_prob": None, "seconds": len(pcm) / 32000}

    def say(self, text: str) -> None:
        if self._speaker is None:
            from riya.voice.tts import TextToSpeech

            self._speaker = TextToSpeech()

        # Do not let the microphone hear RIYA's own voice.
        self.wake.mute_for(max(2.0, len(text) / 12))
        self._speaker.speak(text)
        self.wake.mute_for(0.6)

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

        return bool(self.WAKE_START.match(self.transcribe(pcm).get("text", "")))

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

    def stop(self) -> None:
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
