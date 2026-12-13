"""Hands-free mode: what RIYA may do without asking, and how it makes sure it understood.

autonomy "ask" (default) is today's behaviour. In "auto":
  * reading and looking things up run freely;
  * a change that can be undone runs without a prompt, but only after an intent check: two small
    local models and a plain word rule must agree that the action is what was asked for. Anything
    else falls back to asking out loud ("I think you want ... say yes or no");
  * anything that cannot be undone (permanent delete, formatting, power, uninstall, sending to a
    person, payments, git push, shell commands, ...) is never silent: RIYA says what it is about to do
    and waits for a spoken "approve". No answer means no.

Unknown or new tools count as irreversible: a tool must be named in REVERSIBLE to run unattended.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from riya.tools.safety import RiskLevel, risk_of

# Risky (dangerous-rated) tools whose effect is easy to undo or harmless to repeat.
REVERSIBLE = frozenset({
    "app.launch", "app.open", "app.close", "window.close", "os.window_close",
    "files.delete",  # goes to the trash, with an undo
    "filesystem.mkdir", "os.startup_add", "os.startup_remove", "os.env_set", "os.env_unset",
    "os.type_text", "os.press_key", "os.mouse_move", "os.mouse_click", "os.click_on_screen", "screen.key",
    "phone.tap", "phone.type_text", "calendar.add", "calendar.move",
    "devices.mount", "devices.unmount", "devices.eject", "vpn.up", "vpn.down", "net.public_ip",
})

# Moderate tools that still reach another person or the system itself.
ALWAYS_ASK = frozenset({
    "message.send", "phone.send_text", "phone.send_sms", "phone.call", "share.send", "mail.send", "mail.reply", "mail.delete",
    "calendar.delete", "ha.run", "print.file", "os.power", "filesystem.delete", "os.service_control",
    "os.package_install", "os.package_uninstall", "os.run", "os.registry_write", "os.task_create", "os.task_delete",
    "wifi.forget", "wifi.password", "wifi.hotspot", "bluetooth.remove", "mount.share", "forge.delete_tool",
    "forge.create_tool",
})
ALWAYS_ASK_PREFIXES = ("system.", "ssh.", "logins.", "board.", "mail.send", "payment", "pay.", "billing.")

# Words in the arguments that turn any action into an irreversible one.
RISKY_TEXT = re.compile(
    r"\brm\s+-|\brm\b.*\s-[a-z]*r|\bgit\s+push\b|\bgit\s+reset\s+--hard\b|\bshutdown\b|\breboot\b|\bpoweroff\b|\bhalt\b|\bmkfs\b|\bdd\s+if=|"
    r"\bsudo\b|\bapt(-get)?\s+(remove|purge|autoremove)\b|\bdrop\s+(table|database)\b|\bformat\b|\bwipe\b|\bpurge\b|\bunins?tall\b|"
    r"\bpay(ment)?\b|\bcheckout\b|\bbuy\b|\bpurchase\b|\btransfer\s+money\b|\bsend\s+(an?\s+)?(email|mail|message|sms|text)\b", re.I)

DESTRUCTIVE_TOOL = re.compile(r"delete|remove|kill|close|uninstall|wipe|erase|forget|purge|format|eject|unmount|stop|down|discard", re.I)
DESTRUCTIVE_SPEECH = re.compile(
    r"\b(delet\w*|remov\w*|trash\w*|erase\w*|get rid|clear\w*|clos\w*|kill\w*|quit|exit|stop\w*|uninstall\w*|wipe\w*|discard\w*|"
    r"clean\w*|forget\w*|eject\w*|unmount\w*|disconnect\w*|turn(?:ing)? (?:it )?off|shut\w*|end|drop\w*)\b", re.I)


def classify(tool, arguments: dict | None) -> str:
    """"safe" | "reversible" | "catastrophic" for one call (catastrophic = needs a spoken approve)."""

    name = getattr(tool, "name", str(tool))
    arguments = arguments or {}
    risk = risk_of(tool) if not isinstance(tool, str) else RiskLevel.DANGEROUS

    if risk == RiskLevel.SAFE:
        return "safe"

    if name in ALWAYS_ASK or name.startswith(ALWAYS_ASK_PREFIXES):
        return "catastrophic"

    if any(RISKY_TEXT.search(text) for text in _strings(arguments)):
        return "catastrophic"

    if name == "filesystem.write":
        from pathlib import Path

        try:
            return "catastrophic" if Path(str(arguments.get("path", ""))).expanduser().exists() else "reversible"  # overwriting is not undoable

        except OSError:
            return "catastrophic"

    if risk == RiskLevel.DANGEROUS and name not in REVERSIBLE:
        return "catastrophic"

    return "reversible"


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _strings(item)


def describe(tool_name: str, arguments: dict | None) -> str:
    """The action in plain words, lower case, for "About to ..." and the intent check."""

    from riya.wake.session import friendly_step

    words = friendly_step(tool_name, arguments).lower()
    details = ", ".join(f"{k} {str(v)[:60]}" for k, v in (arguments or {}).items() if v not in (None, "", [], {}))

    return f"{words}: {details} [{tool_name}]" if details else f"{words} [{tool_name}]"


@dataclass
class Verdict:
    ok: bool
    means: str = ""
    why: str = ""


def word_rule(transcript: str, tool_name: str) -> str | None:
    """A destructive tool is never run for a request that does not ask for something destructive. None = fine."""

    if DESTRUCTIVE_TOOL.search(tool_name.split(".")[-1]) and not DESTRUCTIVE_SPEECH.search(transcript):
        return f"you did not ask to {tool_name.split('.')[-1].replace('_', ' ')} anything"

    return None


PROMPT = (
    "A voice assistant heard the user say:\n\"{said}\"\n"
    "To carry that out it is about to run ONE step: {action}\n"
    "The request may need other steps too (they are not judged here). Say match=true if this step is something the user "
    "asked for or clearly needs for what they asked. Say match=false if it has a different target, the opposite effect, "
    "or is destructive or unrelated in a way the user did not ask for.\n"
    'Answer with JSON only: {{"match": true or false, "means": "<one short line: what the step does>"}}'
)


class IntentVerifier:
    """Two small local models (2b then 4b) must both say the action matches. Any doubt is a no."""

    def __init__(self, client=None, models=None):
        from riya.local.registry import VERIFIERS

        self._client = client
        self.models = tuple(models or VERIFIERS)

    @property
    def client(self):
        if self._client is None:
            from riya.local.ollama import OllamaClient

            self._client = OllamaClient(timeout=60.0)

        return self._client

    def _installed(self, prefix: str) -> str | None:
        for model in self.client.models():
            if model["name"] == prefix or model["name"].startswith(prefix + "-") or model["name"].startswith(prefix):
                return model["name"]

        return None

    def ask(self, name: str, said: str, action: str, keep_alive: str) -> tuple[bool, str]:
        reply = self.client.chat(
            name, [{"role": "user", "content": PROMPT.format(said=said[:400], action=action[:400])}], fmt="json",
            options={"num_predict": 80, "temperature": 0}, keep_alive=keep_alive)
        text = ((reply.get("message") or {}).get("content") or "").strip()

        try:
            data = json.loads(text)

            return data.get("match") is True, str(data.get("means") or "")[:120]

        except ValueError:
            return bool(re.search(r'"match"\s*:\s*true', text)), ""

    def check(self, said: str, tool_name: str, arguments: dict | None) -> Verdict:
        rule = word_rule(said, tool_name)

        if rule:
            return Verdict(False, "", rule)

        action = describe(tool_name, arguments)
        means = ""

        for index, prefix in enumerate(self.models):
            try:
                name = self._installed(prefix)

                if name is None:
                    return Verdict(False, means, f"the {prefix} model is not installed")

                agreed, line = self.ask(name, said, action, "10m" if index == 0 else "1m")

            except Exception as error:
                return Verdict(False, means, f"the check failed ({type(error).__name__})")

            means = means or line

            if not agreed:
                return Verdict(False, means, f"{prefix} says it does not match")

        return Verdict(True, means)


class Gate:
    """Called before each action that changes something. True = go, False = do not run, None = not our business."""

    def __init__(self, goal: str, ask, verifier=None, load=None, log=None, timeout: float = 60.0):
        self.goal = goal
        self.ask = ask  # ask(prompt, timeout) -> bool, by voice (an unanswered question is a no)
        self.verifier = verifier or IntentVerifier()
        self.load = load or _load_mode
        self.log = log or (lambda **fields: None)
        self.timeout = timeout

    def __call__(self, tool, arguments: dict) -> bool | None:
        if self.load() != "auto":
            return None

        name = getattr(tool, "name", str(tool))
        kind = classify(tool, arguments)

        if kind == "safe":
            return None

        plain = describe(name, arguments).rsplit(" [", 1)[0]

        if kind == "catastrophic":
            allowed = bool(self.ask(f"About to {plain}. Say approve to go ahead.", self.timeout))
            self.log(event="autonomy", tool=name, kind=kind, asked=True, allowed=allowed)

            return allowed

        verdict = self.verifier.check(self.goal, name, arguments)

        if verdict.ok:
            self.log(event="autonomy", tool=name, kind=kind, verified=True, means=verdict.means, allowed=True)

            return True

        allowed = bool(self.ask(f"I think you want me to {plain}. Say yes or no.", self.timeout))
        self.log(event="autonomy", tool=name, kind=kind, verified=False, why=verdict.why, asked=True, allowed=allowed)

        return allowed


def _load_mode() -> str:
    from riya.wake import config

    return str(config.load().get("autonomy") or "ask")
