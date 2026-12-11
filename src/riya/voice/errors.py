VOICE_HELP = (
    "Voice needs optional packages. Install them with:\n"
    "    pip install \"riya[voice]\"\n"
    "That adds offline speech recognition (faster-whisper or Vosk), a "
    "microphone driver and text-to-speech. Speaking works without it on "
    "Windows (built-in speech), macOS (say) and Linux (espeak or spd-say)."
)


class VoiceUnavailable(RuntimeError):
    """A voice feature is not installed. The message says how to enable it."""

    def __init__(self, what: str):
        super().__init__(f"{what}\n{VOICE_HELP}")
        self.what = what
