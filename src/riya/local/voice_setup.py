"""`riya setup voice`: download small offline speech models after asking."""

from __future__ import annotations

import os
import shutil
import zipfile

from riya.local import policy
from riya.local.setup import ask_yes
from riya.paths import riya_home

VOSK_URL = "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"
VOSK_DIR = "vosk-model-small-en-us-0.15"
PIPER_REPO = "rhasspy/piper-voices"
PIPER_FILES = ["en/en_US/lessac/low/en_US-lessac-low.onnx", "en/en_US/lessac/low/en_US-lessac-low.onnx.json"]
WHISPER_MODEL = "tiny.en"


def vosk_path() -> str:
    return str(riya_home() / "models" / VOSK_DIR)


def voice_status() -> dict:
    voices = list((riya_home() / "voices").glob("*.onnx"))

    return {
        "whisper": _has("faster_whisper"),
        "vosk_lib": _has("vosk"),
        "vosk_model": os.path.isdir(vosk_path()),
        "piper_lib": _has("piper"),
        "piper_voice": bool(voices),
    }


def _has(module: str) -> bool:
    import importlib.util

    return importlib.util.find_spec(module) is not None


def fetch(url: str, dest: str, out=print) -> None:
    import requests

    with requests.get(url, stream=True, timeout=(10, 120)) as response:
        response.raise_for_status()

        with open(dest, "wb") as file:
            for block in response.iter_content(1 << 20):
                file.write(block)


def setup_voice(assume_yes=False, input_fn=input, out=print, fetcher=fetch, hf_download=None,
                whisper_loader=None) -> int:
    if policy.is_offline():
        out("RIYA is offline (RIYA_OFFLINE), so nothing can be downloaded. Unset it to run setup.")

        return 1

    status = voice_status()
    wanted = []

    if status["whisper"]:
        wanted.append(("Speech recognition: faster-whisper tiny.en", 0.08, "whisper"))

    # Vosk serves as the wake-word spotter, and as the recogniser when whisper is absent.
    if status["vosk_lib"] and not status["vosk_model"]:
        wanted.append(("Wake word 'Riya' (and speech fallback): Vosk small English", 0.04, "vosk"))

    if status["piper_lib"] and not status["piper_voice"]:
        wanted.append(("Voice: Piper en_US-lessac-low", 0.07, "piper"))

    if not (status["whisper"] or status["vosk_lib"]) or not status["piper_lib"]:
        out('Some voice packages are missing. Install them first:  pip install "riya[voice]"')

    if not wanted:
        out("Voice models are already in place.")

        return 0

    out("Voice models to download (small, all run offline afterwards):")

    for label, gb, _ in wanted:
        out(f"  {label}  ~{gb * 1024:.0f} MB")

    if not ask_yes("Download these now?", assume_yes, input_fn):
        return 1

    kinds = {w[2] for w in wanted}

    with policy.allow_network():
        if "whisper" in kinds:
            out("  fetching speech recognition model ...")

            if whisper_loader is None:
                from faster_whisper import WhisperModel as whisper_loader

            whisper_loader(WHISPER_MODEL, device="cpu", compute_type="int8")

        if "vosk" in kinds:
            out("  fetching Vosk model ...")
            models = riya_home() / "models"
            models.mkdir(exist_ok=True)
            archive = str(models / "vosk.zip")
            fetcher(VOSK_URL, archive, out)

            with zipfile.ZipFile(archive) as bundle:
                bundle.extractall(models)

            os.remove(archive)

        if "piper" in kinds:
            out("  fetching Piper voice ...")

            if hf_download is None:
                from huggingface_hub import hf_hub_download as hf_download

            voices = riya_home() / "voices"
            voices.mkdir(exist_ok=True)

            for name in PIPER_FILES:
                cached = hf_download(repo_id=PIPER_REPO, filename=name)
                shutil.copy(cached, voices / os.path.basename(name))

    out("Voice is ready. Try:  riya speak \"hello\"   and   riya voice")

    return 0
