"""Self-teach on failure: when RIYA cannot do something it learns how, by itself, on this computer.

When a goal fails (or no tool fit), `Teacher.learn` runs a short, time-capped pass (about two minutes, at most three tries):

    diagnose -> search the web for how -> read the top pages -> the LOCAL model writes a plan
    -> make it (a forge tool, sandbox-tested, or a few shell steps) -> try it once -> save it

A success is saved as a skill (`taught-...`), the forge keeps the tool, and a memory note says how, so the same request next time is
answered by `Teacher.known` straight away with no web and no model. A failure is saved as a LESSON (what was tried and the error),
so a dead end is not walked twice. Nothing here calls a cloud AI or another agent; the model is the one already running, the web is
`riya.web`, and every tool run goes through the same safety and approvals as any other step (never-allowed commands stay blocked).
"""

from __future__ import annotations

import json
import re
import time
from urllib.parse import urlparse

from riya.agent.adapter import extract_json
from riya.agent.skills import SkillStore, replay
from riya.ai.generation import GenerationConfig
from riya.paths import riya_home
from riya.tools.never_allowed import check_call

BUDGET_SECONDS = 120
MAX_TRIES = 3
MAX_PAGES = 2
PAGE_CHARS = 2500
LESSON_DAYS = 7
GIVE_UP_AFTER = 6          # lessons for one goal within LESSON_DAYS: stop trying, just say what is needed
MATCH = 0.85
FILLER = {"please", "can", "you", "could", "would", "the", "a", "an", "for", "me", "to", "my", "now", "just", "hey", "ok", "okay"}
NOT_A_GAP = re.compile(r"declin|not approved|did not approve|not clear this is what|held for approval|blocked|you stopped|cancel", re.I)
CANNOT = re.compile(r"\b(?:can'?t|cannot|could not|couldn'?t|unable|don'?t know how|no tool|not able to|do not have a tool)\b|"
                    r"\b(?:don'?t|do not) have (?:a |any )?(?:live |real-?time |direct |current )?(?:access|way|tool|ability|data)|no (?:live|real-?time) (?:access|data)", re.I)
ERRORISH = re.compile(r"^\W*(?:error|traceback|exception|failed)\b|['\"]error['\"]\s*:|\berror\s*:|\bhttp error\b|traceback \(most recent|\b(?:404|403|500|502|503)\b.{0,20}(?:not found|forbidden|error|unavailable)", re.I)
SAY = "learn.note"


def goal_key(goal: str) -> str:
    """The request without the chat context the popup adds, filler words or punctuation: the same ask maps to the same key."""

    first = re.sub(r"^\s*(?:hey |ok |okay )?riya\b[,:]?", "", (goal or "").split("\n", 1)[0].lower())
    words = [w for w in re.findall(r"[a-z0-9']+", first) if w not in FILLER]

    return " ".join(words)


def similar(a: str, b: str) -> float:
    x, y = set(a.split()), set(b.split())

    return len(x & y) / len(x | y) if x and y else 0.0


class TaughtStore:
    """~/.riya/taught.json: what RIYA taught itself (goal -> skill) and the lessons from what did not work."""

    def __init__(self, path=None, clock=time.time):
        self.path = path
        self.clock = clock

    def _path(self):
        return self.path or riya_home() / "taught.json"

    def _all(self) -> dict:
        try:
            data = json.loads(self._path().read_text(encoding="utf-8"))

        except (OSError, ValueError):
            data = {}

        data.setdefault("abilities", {})
        data.setdefault("lessons", [])

        return data

    def _write(self, data: dict) -> None:
        self._path().parent.mkdir(parents=True, exist_ok=True)
        self._path().write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    def find(self, goal: str) -> tuple[str, dict] | None:
        key = goal_key(goal)

        if not key:
            return None

        best = None

        for known, entry in self._all()["abilities"].items():
            score = 1.0 if known == key else similar(known, key)

            if score >= MATCH and (best is None or score > best[0]):
                best = (score, known, entry)

        return (best[1], best[2]) if best else None

    def learned(self, goal: str, skill: str, how: str, sources: list[str]) -> None:
        data = self._all()
        data["abilities"][goal_key(goal)] = {"goal": goal.split("\n", 1)[0][:200], "skill": skill, "how": how[:300], "sources": sources[:3],
                                             "learned": self.clock(), "uses": 0, "failures": 0}
        key = goal_key(goal)
        data["lessons"] = [x for x in data["lessons"] if x["key"] != key]  # it works now: the dead ends are history
        self._write(data)

    def used(self, key: str, ok: bool) -> None:
        data = self._all()
        entry = data["abilities"].get(key)

        if entry is not None:
            entry["uses"] += 1
            entry["failures"] = 0 if ok else entry.get("failures", 0) + 1

            if entry["failures"] >= 2:
                del data["abilities"][key]  # it stopped working twice: forget it, learn again next time

            self._write(data)

    def lesson(self, goal: str, approach: str, error: str) -> None:
        data = self._all()
        data["lessons"].append({"key": goal_key(goal), "approach": approach[:200], "error": error[:300], "when": self.clock()})
        data["lessons"] = data["lessons"][-200:]
        self._write(data)

    def lessons(self, goal: str) -> list[dict]:
        key, cutoff = goal_key(goal), self.clock() - LESSON_DAYS * 86400

        return [x for x in self._all()["lessons"] if x["key"] == key and x["when"] >= cutoff]


def readable(text) -> str:
    """A command's result as plain text: its output, or "exit code N: error" when it failed."""

    import ast

    try:
        value = ast.literal_eval(str(text))

    except (ValueError, SyntaxError):
        return str(text).strip()

    if isinstance(value, dict) and "exit_code" in value:
        if value["exit_code"] != 0:
            return f"exit code {value['exit_code']}: {str(value.get('stderr') or value.get('stdout') or '').strip()[:200]}"

        return str(value.get("stdout") or "").strip()

    if isinstance(value, dict) and set(value) == {"result"}:
        return str(value["result"]).strip()

    return str(text).strip()


def slug(goal: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", goal_key(goal))[:30].strip("-") or "task"


PLAN_PROMPT = """You are RIYA, an assistant on a {os} computer. You could not do this for the user:

GOAL: {goal}
WHY IT FAILED: {why}
{lessons}
Below are pages from the internet about how to do it. Work out ONE concrete way to do the goal here and now, using only what is
read-only or reversible. Never delete, format, uninstall, buy, send or change settings. This computer IS online: a tool may fetch a
free public web API that needs no login with Python's urllib (then say NETWORK: yes and parse the JSON). Prefer a small tool.

{pages}

Answer in EXACTLY this format, nothing else. Either a small Python tool (preferred):

APPROACH: tool
NAME: snake_case_name
DESCRIPTION: one sentence on what the tool does
PARAMETERS: {{"arg": {{"type": "string"}}}}
REQUIRED: arg
NETWORK: yes or no
CHANGES_SYSTEM: no
ARGUMENTS: {{"arg": "the value for THIS goal"}}
CODE:
```python
def run(arg):
    ...
    return {{"result": ...}}

def test():
    assert ...
```

or a few shell commands (one per STEP line, run in order):

APPROACH: steps
STEP: the command

or, if it cannot be done on this computer:

APPROACH: none
NEED: what would be needed"""


def parse_plan(text: str) -> dict | None:
    """The model's answer as {"approach": tool|steps|none, ...}; None when it is not usable."""

    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    as_json = extract_json(text)

    if as_json and as_json.get("approach") in ("tool", "steps", "none"):
        return _tidy(as_json)

    approach = re.search(r"^\s*APPROACH:\s*(tool|steps|none)", text, re.I | re.M)

    if approach:
        kind = approach.group(1).lower()

    elif re.search(r"^\s*STEP:", text, re.I | re.M):
        kind = "steps"

    elif re.search(r"^\s*def run\(", text, re.M):
        kind = "tool"  # small models skip the header lines: a function named run is plainly a tool

    else:
        return None

    def field(label):
        m = re.search(rf"^\s*{label}:[ \t]*(.*)$", text, re.I | re.M)

        return m.group(1).strip() if m else ""

    def as_object(raw):
        try:
            value = json.loads(raw) if raw else {}

        except ValueError:
            return {}

        return value if isinstance(value, dict) else {}

    if kind == "none":
        return {"approach": "none", "need": field("NEED")}

    if kind == "steps":
        return _tidy({"approach": "steps", "steps": re.findall(r"^\s*STEP:[ \t]*(.+)$", text, re.I | re.M)})

    code = re.search(r"CODE:\s*```(?:python)?\s*\n(.*?)```", text, re.S | re.I) or re.search(r"```(?:python)?\s*\n(.*?def run\(.*?)```", text, re.S | re.I) \
        or re.search(r"CODE:\s*\n(.*)", text, re.S | re.I) or re.search(r"^(def run\(.*)", text, re.S | re.M)
    params = as_object(field("PARAMETERS"))

    if not params and code:  # no schema given: take it from the function's own arguments
        sig = re.search(r"def run\(([^)]*)\)", code.group(1))
        params = {a.split("=")[0].split(":")[0].strip(): {"type": "string"} for a in (sig.group(1).split(",") if sig else []) if a.strip() and not a.strip().startswith("*")}

    return _tidy({"approach": "tool", "name": field("NAME"), "description": field("DESCRIPTION"), "parameters": params,
                  "required": [r.strip() for r in field("REQUIRED").split(",") if r.strip() and r.strip().lower() != "none"],
                  "network": field("NETWORK").lower().startswith("y"), "changes_system": field("CHANGES_SYSTEM").lower().startswith("y"),
                  "arguments": as_object(field("ARGUMENTS")), "code": code.group(1).strip() if code else ""})


def _tidy(plan: dict) -> dict | None:
    if plan["approach"] == "tool":
        if not plan.get("code"):
            return None

        if not plan.get("name"):
            plan["name"] = "tool_" + re.sub(r"[^a-z0-9]+", "_", (plan.get("description") or "made").lower())[:24].strip("_")

    if plan["approach"] == "steps":
        plan["steps"] = [str(s).strip() for s in plan.get("steps", []) if str(s).strip()][:6]

        if not plan["steps"]:
            return None

    return plan


def pages_text(pages: list[dict]) -> str:
    return "\n\n".join(f"--- {p.get('title') or p['url']} ({p['url']})\n{(p.get('text') or '')[:PAGE_CHARS]}" for p in pages) or "(no pages could be read)"


class Teacher:
    """One goal's learning. All the outside things are injected so a test can use fakes."""

    def __init__(self, goal, loop, tools, backend, on_event=None, memory=None, store=None, skills=None, forge=None,
                 search=None, read=None, ask=None, brain=None, clock=time.monotonic, budget=BUDGET_SECONDS, tries=MAX_TRIES, stop=None):
        self.goal = goal
        self.loop = loop
        self.tools = tools
        self.backend = backend
        self.on_event = on_event or (lambda kind, **data: None)
        self.memory = memory
        self.store = store or TaughtStore()
        self.skills = skills or SkillStore()
        self.forge = forge
        self._search, self._read, self._ask, self._brain, self._chosen = search, read, ask, brain, None
        self.clock = clock
        self.budget = budget
        self.tries = tries
        self.stop = stop or (lambda: False)
        self.step = 0
        self.queries: list[str] = []

    # -- the owner is told ---------------------------------------------------------------

    def say(self, text: str, **extra) -> None:
        self.step += 1
        self.on_event("call", step=self.step, tool=SAY, arguments={"say": text, **extra})
        self.on_event("result", ok=True, output=text)

    # -- the second time: no web, no model -----------------------------------------------

    def known(self):
        """The saved way to do this goal, run now. An AgentResult when it worked, None to carry on normally."""

        from riya.agent.loop import AgentResult, Step

        found = self.store.find(self.goal)

        if found is None:
            return None

        key, entry = found

        try:
            skill = self.skills.get(entry["skill"])

        except Exception:
            self.store.used(key, False)

            return None

        ok, results = self._replay(skill)
        self.store.used(key, ok)
        self.skills.record(entry["skill"], ok)

        if not ok:
            return None

        steps = [Step(i, tool, {}, True, text) for i, (tool, _, text) in enumerate(results, 1)]

        return AgentResult(goal=self.goal, summary=self._summary(entry, results), success=True, steps=steps)

    @staticmethod
    def _summary(entry: dict, results) -> str:
        return readable(results[-1][2])[:400] if results else "Done."

    def _replay(self, skill: dict):
        for step in skill["steps"]:  # the goal's tool shortlist may have switched these off; a saved way needs them
            tool = self.tools.get_tool(step["tool"])

            if tool is not None:
                tool.enable()

        previous = self.loop._install_safety()

        def on_step(kind, **data):
            if kind == "call":
                self.loop._current = (data["tool"], data["arguments"])

            self.on_event(kind, **data)

        try:
            return replay(skill, self.tools, None, on_step)

        finally:
            self.tools.api.safety.confirm = previous

    # -- when to learn -------------------------------------------------------------------

    def worth_learning(self, result) -> bool:
        if len(goal_key(self.goal).split()) < 2:
            return False

        text = f"{result.summary} " + " ".join(s.output[:200] for s in result.steps if not s.ok)

        if NOT_A_GAP.search(text):
            return False

        if result.stopped == "error":
            return False  # the model itself failed; the internet will not fix that

        if result.success:
            return not any(s.ok for s in result.steps) and bool(CANNOT.search(result.summary))  # "no tool fits": it answered but did nothing

        return True

    # -- the pass ------------------------------------------------------------------------

    def learn(self, result):
        """Returns a new AgentResult (what was learned and done, or what was tried), or the original when there is nothing to learn."""

        from riya.agent.loop import AgentResult

        if len(self.store.lessons(self.goal)) >= GIVE_UP_AFTER:
            return result  # already tried this a lot lately: say what is needed, do not search again

        started = self.clock()
        why = (result.summary or "no tool fit").strip()[:300]
        failed = [f"{s.tool}: {s.output[:120]}" for s in result.steps if not s.ok][-2:]
        why = why + (" (" + "; ".join(failed) + ")" if failed else "")
        self.say("I don't know how yet - let me learn (searching)...")
        tried = []
        sources: list[str] = []

        for attempt in range(1, self.tries + 1):
            if self.clock() - started > self.budget or self.stop():
                break

            pages = self._research(attempt, sources, started)

            if self.clock() - started > self.budget or self.stop():
                break

            plan = self._plan(why, pages)

            if plan is None:
                tried.append("the notes I wrote were not usable")
                self.store.lesson(self.goal, f"try {attempt}: planning", "the model's plan could not be understood")
                continue

            if plan["approach"] == "none":
                need = plan.get("need") or "something this computer does not have"
                tried.append(f"it needs {need}")
                self.store.lesson(self.goal, f"try {attempt}: no way found", f"needs {need}")
                why += f" Not possible, said the last notes: {need[:100]}"

                continue

            done = self._make_and_try(plan, attempt)

            if done["ok"]:
                self._save(plan, done, sources)
                self.say(f"I learned how to {self.goal.split(chr(10), 1)[0][:60]} - done, and I will remember it.")
                summary = f"I learned how to do that. {done['output'][:400]}".strip()

                return AgentResult(goal=self.goal, summary=summary, success=True, steps=result.steps + done["steps"])

            tried.append(done["error"][:160])
            self.store.lesson(self.goal, f"try {attempt}: {plan['approach']} {plan.get('name', '')}".strip(), done["error"])
            why += f" Tried: {done['error'][:100]}"

            if done.get("stop"):
                break

        summary = ("I tried to learn how to do that and could not. " + " ".join(f"({i}) {t}." for i, t in enumerate(tried, 1))).strip() if tried else \
            f"{result.summary} I did not have time to learn more."

        return AgentResult(goal=self.goal, summary=summary[:600], success=False, steps=result.steps, stopped=result.stopped)

    # -- learn from the internet ---------------------------------------------------------

    def _research(self, attempt: int, sources: list[str], started: float) -> list[dict]:
        query = self._query(attempt, sources)
        self.step += 1
        self.on_event("call", step=self.step, tool="web.search", arguments={"query": query})

        try:
            found = self._do_search(query)

        except Exception as error:
            self.on_event("result", ok=False, output=str(error))

            return []

        self.on_event("result", ok=True, output=f"{len(found)} results")
        pages: list[dict] = []

        found = [h for h in found if (urlparse(h.get("url", "")).path or "/") != "/"] or found  # a bare home page teaches nothing
        notes = [{"url": h.get("url", ""), "title": h.get("title", ""), "text": h.get("snippet", "")} for h in found if h.get("snippet")]

        for hit in found:
            if len(pages) >= MAX_PAGES or self.clock() - started > self.budget * 0.6 or self.stop():
                break

            url = hit.get("url", "")

            if not url or url in sources:
                continue

            self.step += 1
            self.on_event("call", step=self.step, tool="web.read", arguments={"url": url})

            try:
                page = self._do_read(url)

            except Exception as error:
                self.on_event("result", ok=False, output=str(error))

                continue

            self.on_event("result", ok=True, output=f"read {len(page.get('text', ''))} characters")
            pages.append({"url": url, "title": page.get("title", ""), "text": page.get("text", "")})
            sources.append(url)

        if pages:
            self.say("I read how it is done - working out the steps...")

        return pages or notes[:4]  # no page could be read: what the search itself said

    def _query(self, attempt: int, searched: list[str]) -> str:
        """The model words the search (a question like "what is X" makes a poor one); a plain template when it cannot."""

        topic = goal_key(self.goal)
        fallback = [f"how to {topic} on Linux command line", f"{topic} python script example without api key", f"{topic} linux terminal tutorial"][(attempt - 1) % 3]
        before = "".join(f"- {q}\n" for q in self.queries)
        prompt = (f"Task for a Linux computer: {self.goal.split(chr(10), 1)[0]}\nWrite ONE web search query of at most 9 words that finds a short how-to, "
                  "a command, or a free public no-login web API for doing exactly this. " + (f"Already searched (be different):\n{before}" if before else "") +
                  "Reply with only the query, nothing else.")

        try:
            line = (re.sub(r"<think>.*?</think>", "", self._do_ask(prompt, 40), flags=re.S).strip().splitlines() or [""])[0].strip(" \"'`*")
            line = re.sub(r"^(?:search )?query\s*:\s*", "", line, flags=re.I).strip(" \"'`*")

        except Exception:
            line = ""

        query = line if 3 <= len(line) <= 90 and line.lower() not in (q.lower() for q in self.queries) else fallback
        self.queries.append(query)

        return query

    def _do_search(self, query: str) -> list[dict]:
        if self._search is not None:
            return list(self._search(query))

        from riya import web

        return [r.to_dict() for r in web.search(query, 5)]

    def _do_read(self, url: str) -> dict:
        if self._read is not None:
            return self._read(url)

        from riya import web

        return web.read(url, PAGE_CHARS)

    # -- understand it: the local model --------------------------------------------------

    def _plan(self, why: str, pages: list[dict]) -> dict | None:
        import platform

        lessons = self.store.lessons(self.goal)
        lesson_text = ("Things already tried that did NOT work (do not repeat them):\n" + "\n".join(f"- {x['approach']}: {x['error']}" for x in lessons[-4:]) + "\n") if lessons else ""
        prompt = PLAN_PROMPT.format(os=f"{platform.system()} {platform.release()}", goal=self.goal.split("\n", 1)[0], why=why, lessons=lesson_text, pages=pages_text(pages))

        try:
            return parse_plan(self._do_ask(prompt))

        except Exception:
            return None

    def _do_ask(self, prompt: str, tokens: int = 1400) -> str:
        if self._ask is not None:
            return self._ask(prompt)

        if self._chosen is None:
            # voice runs use the small fast model; writing a tool deserves the bigger local one (still local), loaded once
            try:
                self._chosen = (self._brain() if self._brain else None) or self.backend

            except Exception:
                self._chosen = self.backend

        target = getattr(self._chosen, "planner", self._chosen)

        return target.chat([{"role": "user", "content": prompt}], GenerationConfig(temperature=0.2, max_tokens=tokens)).text

    # -- make it and try it once ---------------------------------------------------------

    def _make_and_try(self, plan: dict, attempt: int) -> dict:
        if plan["approach"] == "steps":
            return self._try_steps(plan)

        return self._try_tool(plan)

    def _try_tool(self, plan: dict) -> dict:
        from riya.forge import Forge, ForgeError

        forge = self.forge or Forge()
        self.say(f"Making a tool for it: {plan['name']}")

        try:
            made = forge.create(plan["name"], plan.get("description") or self.goal, plan["code"], plan.get("parameters"), plan.get("required"),
                                bool(plan.get("network")), bool(plan.get("changes_system")), goal=self.goal)

        except ForgeError as error:
            return {"ok": False, "error": f"the tool was refused: {error}"}

        if not made["tested"]:
            return {"ok": False, "error": f"the tool failed its own test: {made['test']}"[:300]}

        meta = forge.meta(made["name"])
        tool = forge.tool_for(meta)
        self.tools.api.registry.register(tool, replace=True)
        arguments = plan.get("arguments") if isinstance(plan.get("arguments"), dict) else {}

        return self._run_steps([{"tool": tool.name, "arguments": arguments}], f"tool {tool.name}", plan)

    def _try_steps(self, plan: dict) -> dict:
        steps = [{"tool": "os.run", "arguments": {"command": command, "shell": "sh"}} for command in plan["steps"]]

        for step in steps:
            blocked = check_call(step["tool"], step["arguments"])

            if blocked:
                return {"ok": False, "error": f"'{blocked}' is never allowed, so I will not try that"}

        return self._run_steps(steps, "steps", plan)

    def _run_steps(self, steps: list[dict], how: str, plan: dict) -> dict:
        from riya.agent.loop import Step

        self.say("Trying it once...")
        ok, results = self._replay({"steps": steps})
        done = [Step(i, tool, steps[i - 1]["arguments"], good, text) for i, (tool, good, text) in enumerate(results, 1)]

        if not ok:
            error = str(results[-1][2])[:300] if results else "nothing ran"

            return {"ok": False, "error": f"{how} failed: {error}", "stop": bool(NOT_A_GAP.search(error)), "steps": done}

        output = readable(results[-1][2])

        if output.startswith("exit code "):
            return {"ok": False, "error": f"{how} failed: {output}"[:300], "steps": done}

        if not output or output in ("None", "{}", "[]"):
            return {"ok": False, "error": f"{how} ran but gave nothing back", "steps": done}

        if ERRORISH.search(output[:300]):
            return {"ok": False, "error": f"{how} gave an error: {output[:150]}", "steps": done}

        if not self._verify(output):
            return {"ok": False, "error": f"{how} ran but its answer did not do what was asked: {output[:150]}", "steps": done}

        return {"ok": True, "output": output, "steps": done, "how": how, "recipe": steps}

    def _verify(self, output: str) -> bool:
        """The local model reads what the attempt produced and says whether that really answers the goal (nothing is kept on a no)."""

        prompt = (f"A user asked: {self.goal.split(chr(10), 1)[0]}\nA program printed:\n{output[:600]}\n"
                  "VERIFY: does that output genuinely answer or complete the request (not an error, not empty, not unrelated)? Reply with only yes or no.")

        try:
            return self._do_ask(prompt, 8).strip().lower().startswith("yes")

        except Exception:
            return False

    # -- learn it ------------------------------------------------------------------------

    def _save(self, plan: dict, done: dict, sources: list[str]) -> None:
        name = f"taught-{slug(self.goal)}"
        self.skills.save(name, self.goal.split("\n", 1)[0], done["recipe"])
        how = f"{done['how']}" + (f" ({plan['description']})" if plan.get("description") else "")
        self.store.learned(self.goal, name, how, sources)

        if self.memory is not None:
            try:
                self.memory.remember(f"To '{self.goal.split(chr(10), 1)[0][:100]}' I taught myself: use {how}. Saved as skill {name}.", importance=2, tags=["agent", "learned"])

            except Exception:
                pass
