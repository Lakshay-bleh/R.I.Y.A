"""Wires the wake word, the popup session and the window together inside the daemon."""

from __future__ import annotations

import sys
import threading

from riya.wake import config
from riya.wake.chime import play_chime
from riya.wake.launcher import ViewHost
from riya.wake.service import WakeService, WakeUnavailable
from riya.wake.session import PopupSession


class Assistant:
    def __init__(self, state, wake: WakeService | None = None, views: ViewHost | None = None, stt=None, speaker=None,
                 chime=play_chime):
        self.state = state
        self.wake = wake or WakeService(self.on_wake)
        self.wake.on_wake = self.on_wake
        self.views = views or ViewHost()
        self._stt, self._speaker = stt, speaker
        self.error = ""
        self.hotkey = None
        settings = config.load()
        self.session = PopupSession(
            listen=lambda timeout: self.wake.capture(start_timeout=timeout),
            transcribe=self.transcribe,
            submit=lambda goal: state.submit(goal, False, True, source="popup"),
            speak=self.say,
            chime=(chime if settings["chime"] else (lambda: None)),
            open_view=self.views.open,
            follow_up_seconds=float(settings["follow_up_seconds"]),
            speak_enabled=bool(settings["speak"]),
            busy=self.wake.busy,
        )

    # -- speech in and out --------------------------------------------------------------

    def transcribe(self, pcm: bytes) -> str:
        if self._stt is None:
            from riya.voice.stt import select_stt

            self._stt = select_stt()

        return self._stt.transcribe(pcm).strip()

    def say(self, text: str) -> None:
        import time

        if self._speaker is None:
            from riya.voice.tts import TextToSpeech

            self._speaker = TextToSpeech()

        # Do not let the microphone hear RIYA's own voice.
        self.wake.mute_for(max(2.0, len(text) / 12))
        self._speaker.speak(text)
        self.wake.mute_for(0.6)

    # -- events ---------------------------------------------------------------------------

    def on_wake(self, utterance: bytes) -> None:
        self.session.start_voice(utterance)

    def open_popup(self, mode: str = "type") -> bool:
        if mode == "voice":
            return self.session.start_voice(None)

        return self.session.start_typed()

    def start(self) -> None:
        settings = config.load()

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
