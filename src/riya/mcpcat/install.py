"""`riya connect mcp install <name>`: choose a runner, ask for keys, store them
in the vault, register the server, start it and list its tools."""

from __future__ import annotations

import getpass
import re
import shutil
import sys

from riya.connect.secrets import ScopedVault
from riya.connect.store import ConnectionStore
from riya.mcpcat.catalog import McpEntry, get


class InstallError(RuntimeError):
    pass


def pick_runner(entry: McpEntry, which=shutil.which) -> str:
    for runner in entry.runners():
        if which({"npx": "npx", "uvx": "uvx", "docker": "docker"}[runner]):
            return runner

    wanted = {"npx": "Node.js (npx)", "uvx": "uv (uvx; pip install uv)", "docker": "Docker"}
    raise InstallError(f"{entry.title} needs {' or '.join(wanted[r] for r in entry.runners())}, and none is installed.")


def build_command(entry: McpEntry, runner: str, args: dict) -> list[str]:
    template = {"npx": ["npx", "-y", *entry.npx], "uvx": ["uvx", *entry.uvx],
                "docker": ["docker", "run", "-i", "--rm", *sum((["-e", e.name] for e in entry.env), []), *entry.docker]}[runner]

    def fill(part: str) -> str:
        return re.sub(r"\{(\w+)\}", lambda m: str(args.get(m.group(1), m.group(0))) if m.group(1) in args else m.group(0), part)

    return [fill(part) for part in template]


def collect(entry: McpEntry, args: dict, env: dict, ask=input, ask_secret=getpass.getpass,
            interactive: bool | None = None) -> tuple[dict, dict]:
    """Fill in missing arguments and env values (prompting when allowed)."""

    interactive = sys.stdin.isatty() if interactive is None else interactive
    args, env = dict(args), dict(env)

    for spec in entry.args:
        if args.get(spec.name):
            continue

        if spec.default:
            args[spec.name] = spec.default
        elif interactive:
            args[spec.name] = ask(f"{spec.name} ({spec.help}): ").strip()
        else:
            raise InstallError(f"{entry.id} needs --arg {spec.name}=<value> ({spec.help})")

    for var in entry.env:
        if env.get(var.name):
            continue

        if interactive:
            hint = f" ({var.help})" if var.help else ""
            optional = "" if var.required else " [optional, Enter to skip]"
            value = (ask_secret if var.secret else ask)(f"{var.name}{hint}{optional}: ").strip()

            if value:
                env[var.name] = value

        if var.required and not env.get(var.name):
            raise InstallError(f"{entry.id} needs a value for {var.name} ({var.help or 'see the project docs'}). "
                               f"Pass --set {var.name}=... or run interactively.")

    return args, env


def install(name: str, store: ConnectionStore, args: dict | None = None, env: dict | None = None, as_name: str | None = None,
            which=shutil.which, interactive: bool | None = None, ask=input, ask_secret=getpass.getpass) -> dict:
    """Register a catalogue server as a connection. Returns the saved entry."""

    entry = get(name)

    if entry is None:
        raise InstallError(f"No catalogue entry '{name}'. Try: riya connect mcp catalog")

    connection = as_name or entry.id
    args, env = collect(entry, args or {}, env or {}, ask, ask_secret, interactive)
    vault = ScopedVault(f"mcp.{connection}")
    saved_env = []

    for var in entry.env:
        if env.get(var.name):
            vault.set(var.name, env[var.name]) if var.secret else None

            if not var.secret:
                saved_env.append((var.name, env[var.name]))

    settings: dict = {"catalog": entry.id, "autostart": True,
                      "env_secrets": [v.name for v in entry.env if v.secret and env.get(v.name)],
                      "env": dict(saved_env), "args": args}

    if entry.transport == "http":
        url = entry.url

        for key, value in args.items():
            url = url.replace("{" + key + "}", str(value).rstrip("/"))

        settings.update(url=url, auth_header=entry.auth_header, auth_prefix=entry.auth_prefix)
        secret_var = next((v for v in entry.env if v.secret), None)
        secret = env.get(secret_var.name) if secret_var else None
        # An HTTP server's key is its Authorization value.
        store.add(connection, "mcp", settings, secret=secret)
    else:
        runner = pick_runner(entry, which)
        settings["command"] = build_command(entry, runner, args)
        settings["runner"] = runner
        store.add(connection, "mcp", settings)

    return {"name": connection, **settings}
