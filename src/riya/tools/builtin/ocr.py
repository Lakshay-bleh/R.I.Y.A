"""Read text off the screen without a vision model.

Engines, best first: RapidOCR (pip, bundles its models) then the `tesseract`
program. Coordinates are in the latest screenshot's space, so they can be
handed straight to input.click.
"""

from __future__ import annotations

import csv
import io
import re
import subprocess
from pathlib import Path

from riya.tools.builtin.helpers import make_tool, props, s
from riya.tools.builtin.desktop import have, screen_capture

_engine = {"rapid": None}


def _rapid(path: str) -> list[dict]:
    from rapidocr_onnxruntime import RapidOCR  # type: ignore

    if _engine["rapid"] is None:
        _engine["rapid"] = RapidOCR()

    result, _ = _engine["rapid"](path)
    lines = []

    for box, text, score in result or []:
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        lines.append({
            "text": text,
            "x": int(sum(xs) / len(xs)),
            "y": int(sum(ys) / len(ys)),
            "confidence": round(float(score), 2),
        })

    return lines


def _tesseract(path: str) -> list[dict]:
    done = subprocess.run(
        ["tesseract", path, "stdout", "--psm", "11", "tsv"],
        capture_output=True, text=True, timeout=60, check=False,
    )

    if done.returncode != 0:
        raise RuntimeError(done.stderr.strip() or "tesseract failed")

    lines = []

    for row in csv.DictReader(io.StringIO(done.stdout), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()

        if not text or float(row.get("conf") or -1) < 0:
            continue

        lines.append({
            "text": text,
            "x": int(row["left"]) + int(row["width"]) // 2,
            "y": int(row["top"]) + int(row["height"]) // 2,
            "confidence": round(float(row["conf"]) / 100, 2),
        })

    return lines


def read_image(path: str) -> tuple[str, list[dict]]:
    try:
        import rapidocr_onnxruntime  # noqa: F401
    except ImportError:
        if have("tesseract"):
            return "tesseract", _tesseract(path)

        raise RuntimeError(
            "No OCR engine installed. Run: pip install rapidocr-onnxruntime "
            "(or install the tesseract program)."
        )

    return "rapidocr", _rapid(path)


def screen_read_text(find: str = "", path: str = "") -> dict:
    """Return the visible text with positions; with `find`, only matching lines."""
    if path:
        file = Path(path).expanduser()

        if not file.is_file():
            raise FileNotFoundError(f"No such image: {path}")

        source = str(file)
    else:
        source = screen_capture()["path"]

    engine, lines = read_image(source)

    if find:
        wanted = re.sub(r"\s+", " ", find).strip().lower()
        lines = [l for l in lines if wanted in l["text"].lower()]

    return {
        "engine": engine,
        "count": len(lines),
        "lines": lines[:200],
        "note": "x/y are screenshot coordinates, ready for input.click.",
    }


def create_ocr_tools() -> list:
    return [
        make_tool(
            "screen.read_text",
            "Read the text on the screen (OCR) with the position of each line. Use `find` to "
            "locate a button or label by its text, then click its x/y. Works without a vision model.",
            screen_read_text,
            props(find=s("Only return lines containing this text."),
                  path=s("Read this image file instead of the screen.")),
            risk="low", category="screen", tags=("needs-consent",), capabilities=("screen",),
        ),
    ]
