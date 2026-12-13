"""App tools: hand-made packs for the programs people use (git, docker, gh, VS Code, the browser, package managers, ollama,
LibreOffice, npm, mpv/VLC) plus the generic ones that work for any program (app.help, app.cli_read, app.cli_run, app.gui).

A pack is only offered when its program is installed; `riya tools learn` (and the install watcher) offers new ones when
something new is installed."""

from __future__ import annotations

from riya.apptools import registry
from riya.apptools.base import AppError
from riya.apptools.packs import NATIVE, SPECS
from riya.tools.definition import Tool


def _meta(app: str, risk: str, words: str = "") -> dict:
    return {"version": "1.0.0", "author": "RIYA", "category": "apps", "tags": ["builtin", "apps", app, *words.split()[:6]], "capabilities": ["read"] if risk in ("safe", "low") else ["write"],
            "input_description": "See the schema.", "output_description": "What the program printed, and whether it worked.", "risk": risk}


def _plain(handler):
    def go(**kwargs):
        try:
            return handler(**kwargs)

        except AppError as error:
            raise RuntimeError(str(error)) from None

    return go


def _str(description):
    return {"type": "string", "description": description}


def spec_tool(spec) -> Tool:
    return Tool(name=spec.tool_name, description=spec.description + (" (asks first)" if spec.risk == "dangerous" and "asks" not in spec.description else ""),
                handler=_plain(spec.run), input_schema=spec.schema(), metadata=_meta(spec.app, spec.risk, spec.words))


def native_tool(entry) -> Tool:
    app, name, description, handler, params, risk, words, _binary = entry
    props = {k: {"type": t, "description": d} for k, (t, d, _default) in params.items()}
    required = [k for k, (_t, _d, default) in params.items() if default is registry.base.REQUIRED]

    return Tool(name=f"{app}.{name}", description=description, handler=_plain(handler), input_schema={"type": "object", "properties": props, "required": required}, metadata=_meta(app, risk, words))


def pack_tools(only: str | None = None) -> list[Tool]:
    """The hand-made tools of every pack whose program is installed (or of one pack)."""

    tools = []

    for spec in SPECS:
        if (only is None or spec.app == only) and registry.pack_present(spec.app):
            tools.append(spec_tool(spec))

    for entry in NATIVE:
        if (only is None or entry[0] == only) and registry.pack_present(entry[0]):
            tools.append(native_tool(entry))

    return tools


def generic_tools() -> list[Tool]:
    def app_list():
        from riya.wake.apps import installed_apps

        packs = [{"app": app, "installed": registry.pack_present(app), "tools": len(registry.tools_in(app))} for app in registry.pack_names()]

        return {"packs": [p for p in packs if p["installed"]], "not_installed": [p["app"] for p in packs if not p["installed"]],
                "apps": sorted({a.name for a in installed_apps()})[:120]}

    return [
        Tool(name="app.list", description="The programs on this computer and which ones RIYA has deep tools for.", handler=_plain(app_list),
             input_schema={"type": "object", "properties": {}, "required": []}, metadata=_meta("apps", "safe", "apps programs installed list")),
        Tool(name="app.help", description="What RIYA can do in a program (\"what can you do in git\"): its tools, or its command-line commands, or how to use its window.",
             handler=_plain(lambda app: registry.help_for(app)), input_schema={"type": "object", "properties": {"app": _str("Program, like git, docker, chrome, vs code")}, "required": ["app"]},
             metadata=_meta("apps", "safe", "help what can do")),
        Tool(name="app.cli_read", description="Run an installed command-line program with arguments that only look at things (--help, --version, list, status, show, info...). "
             "Refuses anything that could change something.", handler=_plain(lambda app, args="--help": registry.cli_read(app, args)),
             input_schema={"type": "object", "properties": {"app": _str("Program name"), "args": _str("Arguments, like: list --all")}, "required": ["app"]}, metadata=_meta("apps", "low", "cli read help")),
        Tool(name="app.cli_run", description="Run any installed command-line program with arguments (no shell). Can change things, so it asks first. Prefer the program's own pack tools.",
             handler=_plain(lambda app, args="", folder="": registry.cli_run(app, args, folder)),
             input_schema={"type": "object", "properties": {"app": _str("Program name"), "args": _str("Arguments"), "folder": _str("Folder to run in")}, "required": ["app"]}, metadata=_meta("apps", "dangerous", "cli run command")),
        Tool(name="app.gui", description="Open a window app and read what it shows; go on with screen.read / screen.click / screen.type for what is inside it.",
             handler=_plain(lambda app: registry.gui(app)), input_schema={"type": "object", "properties": {"app": _str("App name")}, "required": ["app"]}, metadata=_meta("apps", "moderate", "gui open window")),
    ]


def create_app_tools() -> list[Tool]:
    return [*generic_tools(), *pack_tools()]
