"""Talking, not doing: small talk answered at once, and questions answered in one short
call to the local model (no tools, no planning), so "how are you" or "what is the capital
of France" gets a spoken reply in seconds instead of going through the whole agent."""

from __future__ import annotations

import random
import re
import threading

ACTION_WORDS = ("open", "close", "set", "turn", "switch", "start", "stop", "launch", "create", "make", "delete", "remove", "send",
                "play", "pause", "install", "uninstall", "move", "copy", "rename", "write", "download", "upload", "run", "kill",
                "schedule", "remind", "book", "call", "message", "email", "change", "enable", "disable", "connect", "lock", "restart",
                "shut", "increase", "decrease", "mute", "unmute", "find my", "search my", "list my", "show my", "check my", "post", "commit")
QUESTION_START = re.compile(r"^(what|what's|whats|who|who's|why|how|how's|when|where|which|is|are|was|were|do|does|did|can you tell|"
                            r"tell me|explain|define|describe|give me|say|translate|calculate|could you tell|should i)\b")

SMALL_TALK = [
    (r"^(hi|hello|hey|hiya|yo|namaste|good (morning|afternoon|evening))( riya)?$",
     ["Hi! What can I do for you?", "Hello! How can I help?"]),
    (r"^how (are|r) (you|u)( doing| today)?$|^how's it going$|^what's up$|^whats up$|^sup$",
     ["I'm doing great, thanks for asking. What can I do for you?", "All good here! What do you need?"]),
    (r"^(who|what) are you$|^what('s| is) your name$|^introduce yourself$",
     ["I'm Riya, your assistant on this computer. I can open apps, change settings, answer questions and run tasks for you."]),
    (r"^what can you do$|^help$|^what do you do$",
     ["I can open apps and websites, change volume, brightness, Wi-Fi and Bluetooth, play music, take screenshots, "
      "answer questions, and run longer tasks for you. Just say Riya and tell me."]),
    (r"^(thanks|thank you|thank you so much|thanks a lot|great|awesome|nice|cool|good job|well done)( riya)?$",
     ["You're welcome!", "Happy to help!", "Anytime!"]),
    (r"^(good night|bye|goodbye|see you|see ya)( riya)?$", ["Bye! Just say Riya when you need me."]),
    (r"^(are you there|you there|can you hear me)$", ["Yes, I'm here. What do you need?"]),
]


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9' ]+", " ", text.lower())).strip()


def small_talk(text: str, pick=random.choice) -> str | None:
    said = _clean(text)

    for pattern, replies in SMALL_TALK:
        if re.match(pattern, said):
            return pick(replies)

    return None


def is_question(text: str) -> bool:
    """A question to answer from knowledge, not a task to carry out on the computer."""

    said = _clean(text)

    if not said:
        return False

    if any(re.search(rf"\b{re.escape(word)}\b", said) for word in ACTION_WORDS):
        return False

    if re.search(r"\b(my|this computer|my laptop|my files|my screen|my battery|my wifi)\b", said):
        return False  # about this machine: the agent and its tools know, the model alone does not

    return bool(QUESTION_START.match(said)) or text.strip().endswith("?")


def looks_like_task(text: str) -> bool:
    """Work on this computer, or several steps ("..., then ..."): the agent's job even when it mentions the web."""

    said = _clean(text)

    return (any(re.search(rf"\b{re.escape(word)}\b", said) for word in ACTION_WORDS)
            or bool(re.search(r"\b(?:my|this|these|those) (?:folder|folders|files?|computer|laptop|pc|downloads|desktop|documents|screen|"
                              r"phone|disk|drive|photos|pictures|music|videos|emails?|inbox|calendar)\b", said))
            or bool(re.search(r"\b(?:add|put|create|book|move|delete|cancel|reschedule)\b.*\b(?:meetings?|events?|appointments?|calendar)\b|\b(?:reply|draft|forward|write)\b.*\b(?:e-?mails?|mail)\b"
                              r"|\b(?:flash|program|upload)\b.*\b(?:board|esp32|esp8266|arduino|pico)\b", said))
            or bool(re.search(r"\b(?:then|after that|and also|step by step)\b", said)))


SYSTEM = ("You are Riya, a friendly voice assistant. Answer in one or two short spoken sentences, plain words, "
          "no lists, no markdown. If you do not know, say so briefly.")


class QuickChat:
    """One short answer from the small local model, kept loaded so it answers in seconds."""

    def __init__(self, model: str | None = None, client=None, keep_alive: str = "30m"):
        self._model, self._client, self.keep_alive = model, client, keep_alive
        self._keep_alive_default = keep_alive == "30m"  # the caller did not choose one: the router may
        self._lock = threading.Lock()

    @property
    def client(self):
        if self._client is None:
            from riya.local.ollama import OllamaClient

            self._client = OllamaClient(timeout=90.0)

        return self._client

    def model(self) -> str | None:
        if self._model is None:
            from riya.local.router import choose, installed_models

            pick = choose("light", installed_models(self.client))
            self._model = pick.name or ""

            if pick.name and self._keep_alive_default:
                self.keep_alive = pick.keep_alive

        return self._model or None

    def warm(self) -> bool:
        """Load the model now (in the background) so the first question is not slow."""

        try:
            model = self.model()

            if not model:
                return False

            self.client.chat(model, [{"role": "user", "content": "hi"}], options={"num_predict": 1}, keep_alive=self.keep_alive)

            return True

        except Exception:
            return False

    def complete(self, messages: list[dict], max_tokens: int = 120, temperature: float = 0.2) -> str:
        """One whole reply (used for short translations)."""

        model = self.model()

        if not model:
            raise RuntimeError("no local model is installed; run: riya setup local")

        with self._lock:
            reply = self.client.chat(model, messages, options={"num_predict": max_tokens, "temperature": temperature}, keep_alive=self.keep_alive)

        return ((reply.get("message") or {}).get("content") or "").strip()

    def stream(self, messages: list[dict], max_tokens: int = 160, temperature: float = 0.4):
        """The reply piece by piece as the model writes it."""

        model = self.model()

        if not model:
            raise RuntimeError("no local model is installed; run: riya setup local")

        with self._lock:
            yield from self.client.chat_stream(model, messages, options={"num_predict": max_tokens, "temperature": temperature},
                                               keep_alive=self.keep_alive)

    def answer(self, question: str, facts=(), language: str = "en") -> str:
        """A whole short answer (the streaming path is riya.wake.brain.Brain)."""

        from riya.wake.brain import chat_messages

        model = self.model()

        if not model:
            raise RuntimeError("no local model is installed; run: riya setup local")

        with self._lock:
            reply = self.client.chat(model, chat_messages(question, facts, language),
                                     options={"num_predict": 120, "temperature": 0.4}, keep_alive=self.keep_alive)

        text = ((reply.get("message") or {}).get("content") or "").strip()

        return tidy_answer(text) or "Sorry, I don't have an answer for that."


def tidy_answer(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()

    return re.sub(r"[*_#`]+", "", text).strip()
