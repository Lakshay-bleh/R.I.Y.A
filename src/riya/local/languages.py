"""`riya setup languages`: the multilingual speech model and a Piper voice per language.

Voices come from the Piper voice catalogue (rhasspy/piper-voices). A language without a Piper
voice is spoken with espeak-ng (or the system voice) when one is installed.
"""

from __future__ import annotations

import json
import os
import shutil

# set before huggingface_hub is imported: its newer download path hangs on some networks
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

from riya.local import policy
from riya.paths import riya_home
from riya.wake.language import NAMES

PIPER_REPO = "rhasspy/piper-voices"
# A good default voice per language (any other catalogue voice can be named: `riya setup languages hi_IN-rohan-medium`).
PREFERRED = {"hi": "hi_IN-pratham-medium", "en": "en_US-lessac-low", "es": "es_ES-davefx-medium", "fr": "fr_FR-siwis-medium",
             "de": "de_DE-thorsten-medium", "ml": "ml_IN-meera-medium", "te": "te_IN-maya-medium", "ne": "ne_NP-google-medium"}


def catalogue(hf_download=None) -> dict:
    """Piper's voices.json (cached in ~/.riya/voices)."""

    cached = riya_home() / "voices" / "voices.json"

    if cached.exists():
        try:
            return json.loads(cached.read_text(encoding="utf-8"))

        except ValueError:
            pass

    with policy.allow_network():
        if hf_download is None:
            from huggingface_hub import hf_hub_download as hf_download

        path = hf_download(repo_id=PIPER_REPO, filename="voices.json")

    cached.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(path, cached)

    return json.loads(cached.read_text(encoding="utf-8"))


def voice_for(language: str, voices: dict | None = None) -> dict | None:
    """The voice to fetch for a language ("hi") or a voice name ("hi_IN-rohan-medium"): name, files, size."""

    try:
        voices = voices if voices is not None else catalogue()

    except Exception:
        return None

    if language in voices:
        key = language
    else:
        code = language.split("_")[0].lower()
        mine = sorted((k for k, v in voices.items() if v.get("language", {}).get("family") == code),
                      key=lambda k: ({"medium": 0, "low": 1, "high": 2, "x_low": 3}.get(voices[k].get("quality"), 4), k))

        if not mine:
            return None

        key = PREFERRED.get(code) if PREFERRED.get(code) in mine else mine[0]

    entry = voices[key]
    files = [f for f in entry.get("files", {}) if f.endswith((".onnx", ".onnx.json"))]
    size = sum(entry["files"][f].get("size_bytes", 0) for f in files)
    family = entry.get("language", {}).get("family", key.split("_")[0])

    return {"key": key, "language": NAMES.get(family, family), "code": family, "files": files, "mb": round(size / 1e6)}


def has_voice(code: str) -> bool:
    return any(p.name.lower().startswith(code.lower() + "_") for p in (riya_home() / "voices").glob("*.onnx"))


def download_voice(choice: dict, hf_download=None) -> None:
    if policy.is_offline():
        raise RuntimeError("RIYA is offline, so nothing can be downloaded")

    voices = riya_home() / "voices"
    voices.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

    with policy.allow_network():
        if hf_download is None:
            from huggingface_hub import hf_hub_download as hf_download

        for name in sorted(choice["files"], key=lambda f: f.endswith(".onnx")):  # the .json first: a voice is usable once its .onnx lands
            cached = hf_download(repo_id=PIPER_REPO, filename=name)
            shutil.copy(cached, voices / os.path.basename(name))


def setup_languages(args=(), assume_yes=False, input_fn=input, out=print, hf_download=None, whisper_loader=None, voices=None) -> int:
    """Download the speech model that understands every language, and voices for the languages named (default: Hindi)."""

    from riya.local.setup import ask_yes
    from riya.wake import config

    if policy.is_offline():
        out("RIYA is offline (RIYA_OFFLINE), so nothing can be downloaded. Unset it to run setup.")

        return 1

    wanted = [a for a in args if not a.startswith("-")] or ["hi"]
    model = config.command_model({**config.load(), "languages": "auto"})

    try:
        voices = voices if voices is not None else catalogue(hf_download)

    except Exception as error:
        out(f"Could not read the voice list: {error}")
        voices = {}

    plan = []

    for language in wanted:
        choice = voice_for(language, voices)

        if choice is None:
            out(f"  {language}: no Piper voice exists; espeak-ng or the system voice will speak it if installed.")
        elif has_voice(choice["code"]) and choice["key"] == PREFERRED.get(choice["code"], choice["key"]):
            out(f"  {choice['language']}: voice already installed.")
        else:
            plan.append(choice)

    sizes = {"small": 480, "base": 145, "medium": 1500, "large-v3": 3000}
    out(f"Speech recognition for every language: faster-whisper {model}  ~{sizes.get(model, 200)} MB (once)")

    for choice in plan:
        out(f"Voice for {choice['language']}: Piper {choice['key']}  ~{choice['mb']} MB")

    if not ask_yes("Download these now?", assume_yes, input_fn):
        return 1

    with policy.allow_network():
        out(f"  fetching speech model {model} ...")
        from riya.voice.stt import load_whisper

        load_whisper(model, device="cpu", loader=whisper_loader)

    for choice in plan:
        out(f"  fetching {choice['language']} voice ...")
        download_voice(choice, hf_download)

    config.save(languages="auto")
    out("Done. Speak to Riya in any language; it answers in the same one. Restart the daemon to load the new speech model: "
        "systemctl --user restart riya")

    return 0


__all__ = ["catalogue", "download_voice", "has_voice", "setup_languages", "voice_for"]
