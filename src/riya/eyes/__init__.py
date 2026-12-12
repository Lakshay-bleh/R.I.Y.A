"""Eyes and hands: read the screen, press buttons, type, scroll, move windows, and check it worked.

See riya.eyes.screen for the tools' logic and riya.eyes.helper for the desktop side."""

from riya.eyes.screen import Eyes, EyesError

__all__ = ["Eyes", "EyesError"]
