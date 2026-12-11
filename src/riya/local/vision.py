"""Screen understanding with a small local vision model (no cloud)."""

from __future__ import annotations

import base64
import json
import struct

from riya.local.ollama import OllamaClient, OllamaError

VISION_MODEL = "moondream"
POINT_SCHEMA = {
    "type": "object",
    "properties": {"found": {"type": "boolean"}, "x": {"type": "number"}, "y": {"type": "number"}},
    "required": ["found", "x", "y"],
}


class VisionError(RuntimeError):
    pass


def png_size(data: bytes) -> tuple[int, int]:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise VisionError("Screenshot is not a PNG image.")

    return struct.unpack(">II", data[16:24])


class VisionModel:
    def __init__(self, client: OllamaClient | None = None, model: str = VISION_MODEL):
        self.client = client or OllamaClient()
        self.model = model

    def _ask(self, png: bytes, prompt: str, fmt=None) -> str:
        if not self.client.running() or not self.client.has(self.model):
            raise VisionError(f"The local vision model '{self.model}' is not installed. Run: riya setup local")

        image = base64.b64encode(png).decode("ascii")

        try:
            reply = self.client.chat(self.model, [{"role": "user", "content": prompt}], fmt=fmt,
                                     images=[image], options={"temperature": 0, "num_predict": 300}, timeout=300)

        except OllamaError as error:
            raise VisionError(str(error)) from error

        return reply["message"]["content"].strip()

    def describe(self, png: bytes, question: str | None = None) -> str:
        return self._ask(png, question or "Describe what is on this screen: the windows, text and buttons you can see.")

    def locate(self, png: bytes, target: str) -> tuple[float, float] | None:
        """Where to click for `target`, as fractions of the image (0-1), or None."""

        text = self._ask(
            png,
            f'Find "{target}" in this screenshot. Reply as JSON with found (true/false) and the centre point '
            "x and y as fractions of the image width and height between 0 and 1.",
            fmt=POINT_SCHEMA,
        )

        try:
            data = json.loads(text)

        except ValueError:
            return None

        if not data.get("found"):
            return None

        x, y = float(data["x"]), float(data["y"])

        if not (0 <= x <= 1 and 0 <= y <= 1):
            return None

        return x, y
