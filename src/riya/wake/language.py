"""Every language: what language a request is in, and moving between it and English.

Spoken requests get their language from the speech model; typed ones from their script
(Devanagari is Hindi, Tamil script is Tamil ...). The fast commands understand English, so a
request in another language is put into English for matching, and RIYA answers in the
language it was asked in.
"""

from __future__ import annotations

import re

NAMES = {
    "en": "English", "hi": "Hindi", "bn": "Bengali", "ta": "Tamil", "te": "Telugu", "mr": "Marathi", "gu": "Gujarati", "kn": "Kannada",
    "ml": "Malayalam", "pa": "Punjabi", "ur": "Urdu", "ne": "Nepali", "or": "Odia", "as": "Assamese", "sa": "Sanskrit", "es": "Spanish",
    "fr": "French", "de": "German", "it": "Italian", "pt": "Portuguese", "ru": "Russian", "ja": "Japanese", "ko": "Korean", "zh": "Chinese",
    "ar": "Arabic", "fa": "Persian", "tr": "Turkish", "nl": "Dutch", "pl": "Polish", "uk": "Ukrainian", "id": "Indonesian", "vi": "Vietnamese",
    "th": "Thai", "sv": "Swedish", "no": "Norwegian", "da": "Danish", "fi": "Finnish", "el": "Greek", "he": "Hebrew", "cs": "Czech",
    "ro": "Romanian", "hu": "Hungarian", "sw": "Swahili", "ms": "Malay", "si": "Sinhala",
}

# Unicode blocks that name a language on their own (first match wins)
SCRIPTS = [
    ("ऀ", "ॿ", "hi"), ("ঀ", "৿", "bn"), ("਀", "੿", "pa"), ("઀", "૿", "gu"), ("଀", "୿", "or"),
    ("஀", "௿", "ta"), ("ఀ", "౿", "te"), ("ಀ", "೿", "kn"), ("ഀ", "ൿ", "ml"), ("඀", "෿", "si"),
    ("฀", "๿", "th"), ("؀", "ۿ", "ur"), ("֐", "׿", "he"), ("Ͱ", "Ͽ", "el"), ("Ѐ", "ӿ", "ru"),
    ("가", "힯", "ko"), ("぀", "ヿ", "ja"), ("一", "鿿", "zh"),
]


def name(code: str) -> str:
    return NAMES.get((code or "en").split("_")[0].lower(), code or "English")


def script_language(text: str) -> str:
    """The language a typed request is written in, by its letters ("en" for Latin script)."""

    counts: dict[str, int] = {}

    for char in text or "":
        for low, high, code in SCRIPTS:
            if low <= char <= high:
                counts[code] = counts.get(code, 0) + 1
                break

    letters = sum(1 for c in text or "" if c.isalpha())

    if counts and max(counts.values()) >= max(2, letters * 0.3):
        return max(counts, key=counts.get)

    return "en"


def is_english(code: str | None) -> bool:
    return (code or "en").split("_")[0].lower() == "en"


def reply_rule(code: str) -> str:
    """The line added to a prompt so the answer comes back in the user's language."""

    if is_english(code):
        return ""

    return f"Reply in {name(code)}, written in {name(code)} script, in simple spoken words."


class Translator:
    """Short translations with the small local model (the one kept loaded for quick answers)."""

    def __init__(self, chat):
        self.chat = chat  # QuickChat

    def to_english(self, text: str, code: str) -> str:
        if is_english(code) or not text.strip():
            return text

        out = self.chat.complete(
            [{"role": "system", "content": f"You turn {name(code)} requests spoken to a voice assistant into English. Reply with only the "
                                           "English request on one line: same meaning, no explanation, no answer. Speech recognition "
                                           "misspells words: read each as the closest real word."},
             *EXAMPLES,
             {"role": "user", "content": text}], max_tokens=60, temperature=0.0)

        return first_line(out, text)

    def to_language(self, text: str, code: str) -> str:
        if is_english(code) or not text.strip():
            return text

        out = self.chat.complete(
            [{"role": "system", "content": f"Translate the user's message into {name(code)} ({name(code)} script). "
                                           "Reply with the translation only."},
             {"role": "user", "content": text}], max_tokens=160)

        return _one_line(out) or text


EXAMPLES = [{"role": "user", "content": "जापान की राजदानी बताओ"}, {"role": "assistant", "content": "Tell me the capital of Japan."},
            {"role": "user", "content": "यूट्यूब पर कोई गाना चलाओ"}, {"role": "assistant", "content": "Play a song on YouTube."},
            {"role": "user", "content": "volume thoda kam kar do"}, {"role": "assistant", "content": "Turn the volume down a little."}]


def first_line(out: str, original: str) -> str:
    """The translation only: a model that starts explaining is cut back to its first sentence."""

    line = _one_line((out or "").strip().splitlines()[0] if (out or "").strip() else "")
    sentence = re.match(r"^(.+?[.?!])(?:\s|$)", line)
    line = sentence.group(1) if sentence and len(line.split()) > 2 * len(original.split()) + 6 else line

    return line or original


def _one_line(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)

    return re.sub(r"\s+", " ", text.replace('"', "").strip()).strip()


__all__ = ["NAMES", "Translator", "is_english", "name", "reply_rule", "script_language"]
