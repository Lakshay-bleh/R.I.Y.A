"""The assistant managing itself: models, settings, other models, new skills.

What it may NOT touch is as deliberate as what it may: autonomy, tokens,
server lists and anything that can run commands (tts_command) are changed
only by the user with `jarvis config`, so a confused or manipulated model
cannot widen its own permissions.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import threading

from riya.tools.builtin.helpers import b, enum, i, make_tool, props, s

from .audit import AuditLog
from .settings import jarvis_dir, load_settings, redacted, save_setting

# Settings the assistant may change on its own.
SELF_SETTABLE = {
    "think", "num_ctx", "max_tools", "max_steps", "tool_mode", "speak_replies",
    "user_name", "proactive_minutes", "follow_up_seconds", "language", "wake_words",
    "model", "vision_model", "fast_model",
}
USER_ONLY = {
    "autonomy": "it controls what RIYA may do without asking",
    "ha_token": "it is a credential", "ha_url": "it points RIYA at your home",
    "servers": "it chooses which servers models are loaded from",
    "model_dirs": "it chooses where model files are loaded from",
    "tts_command": "it runs a command", "browser": "it chooses a program to run",
    "piper_voice": "it chooses a file to load",
    "mail_imap": "it chooses the mail server", "mail_smtp": "it chooses the mail server",
    "mail_user": "it is a credential", "mail_password": "it is a credential",
    "mail_from": "it sets who mail appears to come from",
    "calendar_url": "it chooses the calendar server", "calendar_user": "it is a credential",
    "calendar_password": "it is a credential",
}
ROLE_KEY = {"brain": "model", "vision": "vision_model", "fast": "fast_model"}


def skills_dir():
    path = jarvis_dir() / "skills"
    path.mkdir(parents=True, exist_ok=True)

    return path


def _python() -> str:
    # In the packaged binary sys.executable is RIYA itself, not an interpreter.
    if getattr(sys, "frozen", False):
        return shutil.which("python3") or shutil.which("python") or "python3"

    return sys.executable


_NAME = re.compile(r"^[a-z][a-z0-9_]{1,40}$")


class SelfControl:
    def __init__(self, jarvis):
        self.j = jarvis

    # ---------------------------------------------------------------- status

    def status(self) -> dict:
        j = self.j
        roles = getattr(j.stack, "roles", None) if j.stack else None
        settings = redacted(j.settings)
        keep = SELF_SETTABLE | {"autonomy"}

        return {
            "brain": j.brain.name,
            "vision": j.vision.model.id if j.vision else ("same as brain" if j.brain.vision else "none"),
            "background": j.fast.name,
            "memory_search": roles.embed.id if roles and roles.embed else "word overlap",
            "tools": len(j.tools.list_tools()),
            "scheduled_tasks": len(j.scheduler.list()),
            "downloads": dict(j.pulls),
            "settings": {k: v for k, v in settings.items() if k in keep},
            "cannot_change_myself": sorted(USER_ONLY),
        }

    def models(self) -> list:
        from .models import discover, hardware_budget, choose_roles

        found = discover(self.j.settings)
        roles = choose_roles(found, hardware_budget(), self.j.settings)
        picked = {r.key: n for n, r in (("brain", roles.brain), ("vision", roles.vision),
                                        ("background", roles.fast), ("memory", roles.embed)) if r}

        return [{"model": m.id, "runtime": m.kind, "size_b": m.params_b,
                 "tools": m.tools, "vision": m.vision, "embedding": m.embedding,
                 "role": picked.get(m.key, "")} for m in found]

    # -------------------------------------------------------------- changing

    def set_model(self, role: str, name: str) -> dict:
        from .models import discover, _find

        if role not in ROLE_KEY:
            raise ValueError("role must be brain, vision or fast")

        found = _find(discover(self.j.settings), name)

        if found is None:
            raise ValueError(f"No installed model matches '{name}'. See ai.models.")

        self.j.settings = save_setting(ROLE_KEY[role], found.id)
        self.j.reload_models()

        return {"role": role, "now": found.id}

    def set_setting(self, key: str, value: str) -> dict:
        if key in USER_ONLY:
            raise PermissionError(
                f"'{key}' can only be changed by you, with `jarvis config {key} ...` "
                f"({USER_ONLY[key]})."
            )

        if key not in SELF_SETTABLE:
            raise ValueError(f"Unknown or unchangeable setting '{key}'. Changeable: {', '.join(sorted(SELF_SETTABLE))}")

        self.j.settings = save_setting(key, str(value))
        self.j.apply_settings(key)

        return {key: getattr(self.j.settings, key)}

    def reload(self) -> dict:
        self.j.settings = load_settings()
        self.j.reload_models()

        return self.status()

    def pull_model(self, name: str) -> dict:
        from .models import _ollama_host
        from .transports import ollama_pull

        pulls = self.j.pulls

        if pulls.get(name, {}).get("state") == "downloading":
            return {"model": name, "state": "already downloading"}

        pulls[name] = {"state": "downloading", "percent": 0}

        def work():
            def progress(status, done, total):
                if total and done is not None:
                    pulls[name]["percent"] = done * 100 // total

            try:
                ollama_pull(_ollama_host(), name, progress)
                pulls[name] = {"state": "done", "percent": 100}
                self.j.deliver(f"The model {name} finished downloading.")
            except Exception as error:
                pulls[name] = {"state": f"failed: {error}"}

        threading.Thread(target=work, daemon=True).start()

        return {"model": name, "state": "started", "note": "Downloading in the background; see ai.status."}

    # ----------------------------------------------------------- other models

    def _model(self, name: str):
        from .models import discover, _find

        if not name:
            return self.j.stack.roles.brain if self.j.stack and self.j.stack.roles else None

        found = _find(discover(self.j.settings), name)

        if found is None:
            raise ValueError(f"No installed model matches '{name}'. See ai.models.")

        return found

    def ask(self, prompt: str, model: str = "", system: str = "", think: bool = False) -> dict:
        """One question to one model, with no tools: a second opinion, a
        specialist (coder, math), or a bigger model for a hard step."""

        from .transports import strip_thinking, transport_for

        target = self._model(model)

        if target is None:
            reply = self.j.brain.think(system or "Answer concisely.", [{"role": "user", "content": prompt}], [])

            return {"model": self.j.brain.name, "answer": reply.text}

        messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
        reply = transport_for(target, self.j.settings).chat(
            target, messages, temperature=0.3, max_tokens=1500, think=think,
            num_ctx=self.j.settings.num_ctx or 8192,
        )

        return {"model": target.id, "answer": strip_thinking(reply.text)}

    def delegate(self, goal: str, model: str = "") -> dict:
        """Hand a sub-task to a fresh agent. It cannot approve anything, so it
        only uses tools that need no approval."""

        from .agent import Agent
        from .brain import ChatBrain

        target = self._model(model)
        brain = ChatBrain(target, num_ctx=self.j.settings.num_ctx or 8192,
                          max_tools=self.j.settings.max_tools, settings=self.j.settings) if target else self.j.brain
        agent = Agent(brain, self.j.tools, confirm=None, autonomy="supervised", max_steps=10,
                      audit=self.j.audit, vision=self.j.vision, site_of=lambda: self.j.browser.host)
        result = agent.run(goal)

        return {"model": brain.name, "answer": result.answer, "steps": result.steps, "stopped": result.stopped}

    def audit(self, count: int = 15) -> list:
        return [{k: v for k, v in e.items() if k in ("ts", "event", "goal", "tool", "success", "approved", "answer")}
                for e in AuditLog().tail(int(count))]

    def tools(self, query: str = "") -> list:
        from riya.tools.safety import risk_of

        from .toolselect import find_tools

        every = self.j.tools.list_tools()
        picked = find_tools(query, every, limit=25) if query else every

        return [f"{t.name} [{risk_of(t).value}]: {t.description[:90]}" for t in picked]

    # ---------------------------------------------------------------- skills

    def _registry(self) -> dict:
        path = skills_dir() / "skills.json"

        try:
            return json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_registry(self, data: dict) -> None:
        (skills_dir() / "skills.json").write_text(json.dumps(data, indent=1), "utf-8")

    def create_skill(self, name: str, description: str, code: str) -> dict:
        """Teach itself a new ability: a Python script that reads its arguments
        as JSON on stdin and prints its result. The user reads and approves the
        code before it is saved; it is hashed, and refuses to run if altered."""

        if not _NAME.match(name):
            raise ValueError("name must be lowercase letters, digits and underscores, starting with a letter")

        if not code.strip():
            raise ValueError("code cannot be empty")

        folder = skills_dir() / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "skill.py").write_text(code, "utf-8")
        registry = self._registry()
        registry[name] = {"description": description,
                          "sha256": hashlib.sha256(code.encode()).hexdigest()}
        self._save_registry(registry)

        return {"created": name, "run_with": f"skills.run(name='{name}', arguments={{...}})"}

    def list_skills(self) -> list:
        return [{"name": n, "description": v["description"]} for n, v in sorted(self._registry().items())]

    def run_skill(self, name: str, arguments: dict | None = None) -> dict:
        entry = self._registry().get(name)

        if entry is None:
            raise ValueError(f"No skill named '{name}'. See skills.list.")

        script = skills_dir() / name / "skill.py"

        try:
            digest = hashlib.sha256(script.read_bytes()).hexdigest()
        except OSError:
            raise ValueError(f"Skill '{name}' is missing its code.")

        if digest != entry["sha256"]:
            raise PermissionError(
                f"Skill '{name}' was changed after you approved it, so it will not run. "
                "Recreate it with skills.create to review the new code."
            )

        try:
            done = subprocess.run(
                [_python(), str(script)], input=json.dumps(arguments or {}), capture_output=True,
                text=True, timeout=60, cwd=str(script.parent),
            )
        except subprocess.TimeoutExpired:
            raise TimeoutError("The skill took longer than 60 seconds.")

        output = done.stdout.strip()

        try:
            result = json.loads(output)
        except ValueError:
            result = output[:4000]

        if done.returncode != 0:
            raise RuntimeError(f"Skill failed: {done.stderr.strip()[-500:] or output[:500]}")

        return {"result": result}

    def delete_skill(self, name: str) -> dict:
        registry = self._registry()

        if name not in registry:
            raise ValueError(f"No skill named '{name}'.")

        del registry[name]
        self._save_registry(registry)
        shutil.rmtree(skills_dir() / name, ignore_errors=True)

        return {"deleted": name}


def create_ai_tools(jarvis) -> list:
    c = SelfControl(jarvis)
    T = make_tool
    kw = {"category": "ai"}

    return [
        T("ai.status", "Show which models RIYA is using, its settings, downloads in progress, and "
          "what it is not allowed to change itself.", c.status, risk="safe", **kw),
        T("ai.models", "List the local AI models installed and which job each does.", c.models,
          risk="safe", **kw),
        T("ai.set_model", "Switch the model used for a job (brain, vision or fast) to another installed model.",
          c.set_model, props(["role", "name"], role=enum("Which job.", "brain", "vision", "fast"),
                             name=s("Model name, e.g. qwen3:14b.")), **kw),
        T("ai.set_setting", "Change one of RIYA's own settings (think, num_ctx, max_tools, speak_replies, "
          "user_name, proactive_minutes, language...). Permission settings are user-only.",
          c.set_setting, props(["key", "value"], key=s("Setting name."), value=s("New value.")), **kw),
        T("ai.reload", "Rescan for models and settings after something new was installed.", c.reload, **kw),
        T("ai.pull_model", "Download a model through Ollama in the background. Large; always asks.",
          c.pull_model, props(["name"], name=s("Ollama model name, e.g. qwen3:8b.")),
          risk="dangerous", tags=("always-confirm",), capabilities=("network", "write"), **kw),
        T("ai.ask", "Ask another installed local model one question (no tools): a specialist such as a "
          "coding model, a second opinion, or a bigger model for a hard step.",
          c.ask, props(["prompt"], prompt=s("The question."), model=s("Model name (default: current brain)."),
                       system=s("Optional instructions for that model."),
                       think=b("Let a reasoning model think first (slower).")), risk="low", **kw),
        T("ai.delegate", "Hand a sub-task to a fresh agent (optionally on another model). It cannot get "
          "approvals, so it only uses tools that need none.", c.delegate,
          props(["goal"], goal=s("The sub-task."), model=s("Model name (default: current brain).")),
          risk="low", **kw),
        T("ai.audit", "Show what RIYA recently did.", c.audit, props(count=i("How many entries.")),
          risk="safe", **kw),
        T("ai.tools", "List RIYA's tools and their risk level, optionally filtered by a description.",
          c.tools, props(query=s("What you are looking for.")), risk="safe", **kw),

        T("skills.create", "Teach RIYA a new ability by writing a Python script. It reads its arguments as "
          "JSON on stdin and prints its result. The user reviews the code first. Always asks.",
          c.create_skill, props(["name", "description", "code"], name=s("lowercase_name."),
                                description=s("What it does and which arguments it takes."),
                                code=s("The complete Python script.")),
          risk="dangerous", tags=("always-confirm",), capabilities=("write", "execute"), category="skills"),
        T("skills.list", "List the abilities RIYA has taught itself.", c.list_skills, risk="safe", category="skills"),
        T("skills.run", "Run a skill that RIYA created earlier.", c.run_skill,
          props(["name"], name=s("Skill name."), arguments={"type": "object", "description": "Its arguments."}),
          risk="moderate", tags=("needs-consent",), capabilities=("execute",), category="skills"),
        T("skills.delete", "Delete a skill.", c.delete_skill, props(["name"], name=s("Skill name.")),
          category="skills"),
    ]
