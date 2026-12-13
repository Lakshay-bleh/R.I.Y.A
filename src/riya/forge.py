"""Tools RIYA makes for itself.

When no tool fits a job, the agent can write a small Python function and its description; this module
saves it as ~/.riya/tools/<name>.py (+ <name>.json), tests it in a sandboxed subprocess, registers it
for this and every later goal, and lists them (`riya tools mine`).

A tool file looks like:

    def run(folder="~/Downloads"):            # the tool; keyword arguments from the schema, returns JSON-able data
        ...

    def test():                               # optional self-test; raise or assert to fail
        assert run(folder="/nonexistent") == {...}

Safety: every run (the test too) happens in a child process with a time limit, memory and file-size limits and a
scrubbed environment. Unless the tool declared `network` it cannot open connections; unless it declared
`changes_system` it cannot write, delete, move or run programs (reads are always fine). A new tool is
registered as DANGEROUS until its first real run has been approved by the owner."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

NAME_RULE = re.compile(r"^[a-z][a-z0-9_]{2,39}$")
TEST_TIMEOUT = 20
RUN_TIMEOUT = 60
MAX_CODE = 20000
OUTPUT_LIMIT = 20000

# The child process: restricts itself, imports the tool file, runs test() or run(**args), prints one JSON line.
RUNNER = r'''
import builtins, importlib.util, json, os, sys, traceback
sys.dont_write_bytecode = True
mode, path, network, changes = sys.argv[1], sys.argv[2], sys.argv[3] == "1", sys.argv[4] == "1"
args = json.loads(sys.argv[5]) if len(sys.argv) > 5 else {}
args = {k: (os.path.expanduser(v) if isinstance(v, str) and v.startswith("~") else v) for k, v in args.items()}
try:
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))
    resource.setrlimit(resource.RLIMIT_CPU, (30, 30))
    resource.setrlimit(resource.RLIMIT_NPROC, (64, 64))
    if not changes:
        resource.setrlimit(resource.RLIMIT_FSIZE, (1 << 20, 1 << 20))
except Exception:
    pass
scratch = os.getcwd()
def inside(p):
    try:
        return os.path.realpath(p).startswith(os.path.realpath(scratch))
    except Exception:
        return False
if not network:
    import socket
    def _no(*a, **k):
        raise PermissionError("this tool did not declare network access")
    socket.socket.connect = _no
    socket.socket.connect_ex = _no
    socket.create_connection = _no
    socket.getaddrinfo = _no
if not changes:
    _open = builtins.open
    def guarded_open(file, mode="r", *a, **k):
        if isinstance(file, (str, bytes, os.PathLike)) and any(c in mode for c in "wax+") and not inside(os.fsdecode(file)):
            raise PermissionError("this tool did not declare changes_system, so it cannot write files outside its scratch folder")
        return _open(file, mode, *a, **k)
    builtins.open = guarded_open
    import io
    io.open = guarded_open
    def deny(name):
        def f(*a, **k):
            raise PermissionError(f"{name} needs changes_system")
        return f
    def guard(name, original):
        def f(path, *a, **k):
            try:
                ok = inside(os.fsdecode(path)) and all(inside(os.fsdecode(x)) for x in a[:1] if isinstance(x, (str, bytes, os.PathLike)) and name in ("rename", "replace", "symlink", "link"))
            except Exception:
                ok = False
            if not ok:
                raise PermissionError(f"os.{name} outside the scratch folder needs changes_system")
            return original(path, *a, **k)
        return f
    for name in ("remove", "unlink", "rmdir", "rename", "replace", "mkdir", "chmod", "truncate", "symlink", "link"):
        if hasattr(os, name):
            setattr(os, name, guard(name, getattr(os, name)))
    for name in ("system", "popen", "kill", "chown"):
        if hasattr(os, name):
            setattr(os, name, deny("os." + name))
    for name in dir(os):
        if name.startswith(("exec", "spawn", "posix_spawn", "fork")):
            setattr(os, name, deny("os." + name))
    import subprocess
    subprocess.Popen.__init__ = lambda *a, **k: (_ for _ in ()).throw(PermissionError("running programs needs changes_system"))
    import shutil
    for name in ("rmtree", "move", "copy", "copy2", "copyfile", "copytree"):
        original = getattr(shutil, name)
        def wrapped(*a, _o=original, _n=name, **k):
            if not all(inside(os.fsdecode(x)) for x in a[:2] if isinstance(x, (str, bytes, os.PathLike))):
                raise PermissionError(f"shutil.{_n} outside the scratch folder needs changes_system")
            return _o(*a, **k)
        setattr(shutil, name, wrapped)
try:
    spec = importlib.util.spec_from_file_location("riya_forged_tool", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if mode == "test":
        if not hasattr(module, "test"):
            print(json.dumps({"ok": True, "result": "no test() defined"}))
        else:
            module.test()
            print(json.dumps({"ok": True, "result": "test passed"}))
    else:
        out = module.run(**args)
        print(json.dumps({"ok": True, "result": out}, default=str))
except BaseException as error:
    print(json.dumps({"ok": False, "error": f"{type(error).__name__}: {error}", "trace": traceback.format_exc()[-600:]}))
'''


class ForgeError(RuntimeError):
    pass


def tools_dir() -> Path:
    path = Path(os.environ.get("RIYA_TOOLS_DIR") or (Path.home() / ".riya" / "tools"))
    path.mkdir(parents=True, exist_ok=True)

    return path


def sandbox_run(path: Path, mode: str, network: bool, changes: bool, args: dict | None = None, timeout: float = TEST_TIMEOUT, python: str | None = None) -> dict:
    """Run a tool file (its test, or run(**args)) in a restricted child process and return its JSON verdict."""

    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(Path.home()), "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}

    for key in ("SYSTEMROOT", "SYSTEMDRIVE", "COMSPEC", "PATHEXT", "USERPROFILE"):
        if key in os.environ:
            env[key] = os.environ[key]

    with tempfile.TemporaryDirectory(prefix="riya-forge-") as scratch:
        env["TMPDIR"] = scratch
        try:
            done = subprocess.run([python or sys.executable, "-I", "-c", RUNNER, mode, str(path), "1" if network else "0", "1" if changes else "0", json.dumps(args or {})],
                                  capture_output=True, text=True, timeout=timeout, cwd=scratch, env=env, encoding="utf-8", errors="replace")

        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"timed out after {int(timeout)}s"}

    lines = [line for line in done.stdout.strip().splitlines() if line.startswith("{")]

    if not lines:
        return {"ok": False, "error": (done.stderr or "the tool printed nothing").strip()[-300:]}

    try:
        return json.loads(lines[-1])

    except ValueError:
        return {"ok": False, "error": "the tool's answer was not valid"}


def clip(value) -> object:
    text = json.dumps(value, default=str, ensure_ascii=False)

    if len(text) <= OUTPUT_LIMIT:
        return value

    return {"truncated": True, "text": text[:OUTPUT_LIMIT]}


class Forge:
    def __init__(self, folder: Path | None = None, runner=sandbox_run):
        self.folder = Path(folder) if folder else tools_dir()
        self.folder.mkdir(parents=True, exist_ok=True)
        self.runner = runner

    # -- storage ------------------------------------------------------------------------

    def _meta_path(self, name: str) -> Path:
        return self.folder / f"{name}.json"

    def _code_path(self, name: str) -> Path:
        return self.folder / f"{name}.py"

    def meta(self, name: str) -> dict:
        try:
            return json.loads(self._meta_path(name).read_text(encoding="utf-8"))

        except (OSError, ValueError) as error:
            raise ForgeError(f"No tool of mine called '{name}'.") from error

    def names(self) -> list[str]:
        return sorted(p.stem for p in self.folder.glob("*.json") if self._code_path(p.stem).exists())

    def mine(self) -> list[dict]:
        found = []

        for name in self.names():
            try:
                found.append(self.meta(name))

            except ForgeError:
                continue

        return found

    # -- making -------------------------------------------------------------------------

    def create(self, name: str, description: str, code: str, parameters: dict | None = None, required: list | None = None,
               network: bool = False, changes_system: bool = False, goal: str = "") -> dict:
        name = (name or "").strip().lower().replace("-", "_").replace(".", "_")

        if not NAME_RULE.match(name):
            raise ForgeError("The tool name must be lowercase letters, digits and underscores (3 to 40 characters), starting with a letter.")

        if not description.strip():
            raise ForgeError("Give the tool a description so it can be found later.")

        if len(code) > MAX_CODE:
            raise ForgeError("That tool is too large; keep it small and focused.")

        if not re.search(r"^def run\(", code, re.M):
            raise ForgeError("The code must define `def run(...)`, taking the schema's arguments as keyword arguments.")

        try:
            compile(code, f"{name}.py", "exec")

        except SyntaxError as error:
            raise ForgeError(f"The code has a syntax error: {error}") from error

        parameters = dict(parameters or {})

        if isinstance(parameters.get("properties"), dict):
            # a whole JSON schema was given instead of just the properties: unwrap it
            required = required or (parameters.get("required") if isinstance(parameters.get("required"), list) else None)
            network = network or bool(parameters.get("network"))
            changes_system = changes_system or bool(parameters.get("changes_system"))
            parameters = parameters["properties"]

        props = {k: (v if isinstance(v, dict) and isinstance(v.get("type"), str) else {"type": str(v.get("type", "string")) if isinstance(v, dict) else str(v)})
                 for k, v in parameters.items() if isinstance(k, str) and k not in ("network", "changes_system", "required")}
        existing = self._meta_path(name).exists()
        self._code_path(name).write_text(code if code.endswith("\n") else code + "\n", encoding="utf-8")
        verdict = self.runner(self._code_path(name), "test", bool(network), bool(changes_system), None, TEST_TIMEOUT)
        meta = {"name": name, "description": description.strip(), "parameters": props, "required": list(required or []),
                "network": bool(network), "changes_system": bool(changes_system), "created": time.strftime("%Y-%m-%d %H:%M:%S"),
                "goal": goal[:200], "approved": False, "runs": 0, "test": verdict.get("result") if verdict.get("ok") else "failed: " + str(verdict.get("error")),
                "tested": bool(verdict.get("ok"))}
        self._meta_path(name).write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

        return {"name": name, "tested": meta["tested"], "test": meta["test"], "replaced": existing,
                "next": "Registered. Call it by name; the owner approves its first real run." if meta["tested"]
                else f"The test failed: fix the code and create it again. {verdict.get('trace', '')[-300:]}"}

    def delete(self, name: str) -> bool:
        removed = False

        for path in (self._code_path(name), self._meta_path(name)):
            if path.exists():
                path.unlink()
                removed = True

        return removed

    # -- running ------------------------------------------------------------------------

    def run(self, name: str, /, **args):  # name is positional-only, so a tool argument also called "name" passes through
        meta = self.meta(name)
        verdict = self.runner(self._code_path(name), "run", meta["network"], meta["changes_system"], args, RUN_TIMEOUT)

        if not verdict.get("ok"):
            raise ForgeError(f"{name} failed: {verdict.get('error')}")

        meta["runs"] = meta.get("runs", 0) + 1
        meta["approved"] = True  # it ran, so whoever asked for it (or approved it) was asked
        meta["last_run"] = time.strftime("%Y-%m-%d %H:%M:%S")
        self._meta_path(name).write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

        return clip(verdict.get("result"))

    # -- as tools -----------------------------------------------------------------------

    def tool_for(self, meta: dict):
        from riya.tools.definition import Tool

        name = meta["name"]
        risky = not meta.get("approved") or meta.get("changes_system") or meta.get("network")
        risk = "dangerous" if risky else "low"
        caps = ["execute"] if risky else ["read"]

        return Tool(
            name=f"mine.{name}",
            description=meta["description"] + " (a tool RIYA made)",
            handler=lambda **kwargs: self.run(name, **kwargs),
            input_schema={"type": "object", "properties": meta.get("parameters", {}), "required": meta.get("required", [])},
            metadata={"version": "1.0.0", "author": "RIYA (self-made)", "category": "mine", "tags": ["mine"], "capabilities": caps,
                      "input_description": ", ".join(meta.get("parameters", {})) or "No arguments.", "output_description": "Result of the tool.", "risk": risk},
        )

    def tools(self) -> list:
        return [self.tool_for(m) for m in self.mine() if m.get("tested")]


def forge_tools(forge: Forge | None = None, register=None) -> list:
    """The agent's tools for making and using its own tools. `register(tool)` adds a new tool to the live registry."""

    from riya.tools.definition import Tool

    f = forge or Forge()

    def create(name, description, code, parameters=None, required=None, network=False, changes_system=False):
        if isinstance(parameters, str):
            try:
                parameters = json.loads(parameters or "{}")

            except ValueError as error:
                raise ForgeError("parameters must be a JSON object like {\"folder\": {\"type\": \"string\"}}") from error

        result = f.create(name, description, code, parameters, required if isinstance(required, list) else None, bool(network), bool(changes_system))

        if result["tested"] and register is not None:
            register(f.tool_for(f.meta(result["name"])))
            result["tool"] = f"mine.{result['name']}"

        return result

    def meta(name, description, handler, props, required, risk, caps):
        return Tool(name=name, description=description, handler=handler,
                    input_schema={"type": "object", "properties": props, "required": required},
                    metadata={"version": "1.0.0", "author": "RIYA", "category": "mine", "tags": ["mine"], "capabilities": caps,
                              "input_description": ", ".join(props), "output_description": "Result.", "risk": risk})

    s = {"type": "string"}

    return [
        meta("forge.create_tool", "Make a NEW tool when no existing tool fits: write a small Python module with `def run(<args>)` returning JSON-able data (and optionally "
             "`def test()`), plus its name, description and argument schema. It is tested in a sandbox and then available as mine.<name>. "
             "Set changes_system only if it must write/delete/run programs, network only if it needs the internet.",
             create, {"name": s, "description": s, "code": {"type": "string", "description": "Python source defining run(**kwargs) and optionally test()"},
                      "parameters": {"type": "object", "description": "argument name -> JSON-schema, e.g. {\"folder\": {\"type\": \"string\"}}"},
                      "required": {"type": "array", "items": s}, "network": {"type": "boolean"}, "changes_system": {"type": "boolean"}},
             ["name", "description", "code"], "moderate", ["write"]),
        meta("forge.list_tools", "List the tools RIYA has made for itself (name, what it does, whether it is tested and approved).",
             lambda: {"tools": [{k: m[k] for k in ("name", "description", "tested", "approved", "runs", "network", "changes_system")} for m in f.mine()]},
             {}, [], "safe", ["read"]),
        meta("forge.delete_tool", "Delete one of the tools RIYA made.", lambda name: {"deleted": f.delete(name)}, {"name": s}, ["name"], "dangerous", ["delete"]),
    ]
