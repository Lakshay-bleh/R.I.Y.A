"""Voice: wake word, speech-to-text, text-to-speech.

All voice libraries are optional (`pip install riya[voice]`). Importing this
package never fails; asking for a missing engine raises VoiceUnavailable with
instructions.
"""

from riya.voice.errors import VOICE_HELP, VoiceUnavailable

__all__ = ["VOICE_HELP", "VoiceUnavailable"]
