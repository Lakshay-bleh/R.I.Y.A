"""Top-level subcommands: `riya do`, `riya voice`, `riya connect`, `riya daemon`...

Each handler takes the argument list after the subcommand and returns an
exit code. The same handlers back the matching shell commands.
"""

from __future__ import annotations

import getpass
import json
import os
import sys

from riya import __version__

SUBCOMMANDS = {"do", "voice", "speak", "connect", "daemon", "autostart", "schedule", "brain", "audit"}


def _init_config() -> None:
    try:
        from riya.core.config import initialize_config

        initialize_config()

    except Exception:
        pass


def cli_confirm(tool, arguments) -> bool:
    shown = ", ".join(f"{k}={v!r}" for k, v in arguments.items())
    label = f"{tool.name}({shown})" if arguments else tool.name

    try:
        answer = input(f"  ? Allow {label}? [y/N] ")

    except (EOFError, KeyboardInterrupt):
        print()

        return False

    return answer.strip().lower() in ("y", "yes")


def _flags(args: list[str], valued: set[str], boolean: set[str], stop_after: int | None = None):
    """Tiny argument parser: returns (options, positionals).

    With stop_after=N, everything after the Nth positional is kept verbatim
    as positionals (so a server's own --flags are not mistaken for ours).
    """

    options: dict = {}
    rest: list[str] = []
    index = 0

    while index < len(args):
        arg = args[index]

        if stop_after is not None and len(rest) >= stop_after:
            rest.extend(args[index:])
            break

        if arg in boolean:
            options[arg.lstrip("-")] = True

        elif arg in valued:
            if index + 1 >= len(args):
                raise SystemExit(f"{arg} needs a value")

            index += 1
            options.setdefault(arg.lstrip("-"), []).append(args[index])

        else:
            rest.append(arg)

        index += 1

    return options, rest


# ---------------------------------------------------------------- do


def cmd_do(args: list[str]) -> int:
    from riya.agent.runtime import run_agent
    from riya.ai.providers import NoBackendError, resolve_backend

    options, rest = _flags(args, {"--steps"}, {"--autonomous", "--local"})
    goal = " ".join(rest).strip()

    if not goal:
        print('Usage: riya do [--autonomous] [--steps N] [--local] "<goal>"')

        return 2

    _init_config()
    steps = int(options.get("steps", [12])[0])
    autonomous = True if options.get("autonomous") else None

    # Prefer the daemon when it is running (shared memory, one brain).
    if not options.get("local"):
        from riya.daemon.client import DaemonClient, DaemonError

        client = DaemonClient()

        if client.info and client.is_running():
            from riya.agent.loop import print_event

            print("(using the RIYA daemon)")

            try:
                result = client.run_goal(goal, cli_confirm, bool(autonomous), print_event)

            except DaemonError as error:
                print(f"Error: {error}")

                return 1

            print(f"\n{result.summary}")

            return 0 if result.success else 1

    try:
        choice = resolve_backend()

    except NoBackendError as error:
        print(error)

        return 1

    print(f"Brain: {choice}")

    try:
        result = run_agent(goal, cli_confirm, autonomous, max_steps=steps, choice=choice)

    except KeyboardInterrupt:
        print("\nStopped.")

        return 130

    print()
    print(result.summary)

    return 0 if result.success else 1


# --------------------------------------------------------------- speak


def cmd_speak(args: list[str]) -> int:
    from riya.agent.runtime import setting
    from riya.voice import VoiceUnavailable
    from riya.voice.tts import TextToSpeech

    text = " ".join(args).strip()

    if not text:
        print("Usage: speak <text>")

        return 2

    _init_config()

    try:
        engine = TextToSpeech(setting("tts_engine", "auto")).speak(text)

    except VoiceUnavailable as error:
        print(error)

        return 1

    print(f"(spoken with {engine})")

    return 0


# --------------------------------------------------------------- voice


def cmd_voice(args: list[str]) -> int:
    from riya.agent.runtime import run_agent, setting
    from riya.voice import VoiceUnavailable
    from riya.voice.assistant import VoiceAssistant
    from riya.voice.stt import Microphone, select_stt
    from riya.voice.tts import TextToSpeech

    options, _ = _flags(args, {"--wake", "--ptt", "--stt"}, {"--no-wake", "--autonomous"})
    _init_config()
    wake = options.get("wake", [setting("wake_word", "riya")])

    try:
        stt = select_stt(options.get("stt", [None])[0])
        mic = Microphone()
        mic._open().__enter__  # fail early (before we announce anything) if no microphone driver
        hotkey = None

        if options.get("ptt"):
            from riya.voice.hotkey import make_hotkey_wait

            hotkey = make_hotkey_wait(options["ptt"][0])

    except VoiceUnavailable as error:
        print(error)

        return 1

    tts = TextToSpeech(setting("tts_engine", "auto"))
    autonomous = True if options.get("autonomous") else None

    from riya.daemon.client import DaemonClient

    client = DaemonClient()
    use_daemon = bool(client.info and client.is_running())

    def run_goal(goal, confirm):
        quiet = lambda kind, **data: None

        if use_daemon:
            return client.run_goal(goal, confirm, bool(autonomous), quiet)

        return run_agent(goal, confirm, autonomous, on_event=quiet)

    assistant = VoiceAssistant(
        stt, tts, mic, run_goal, wake_words=wake, hotkey_wait=hotkey, wake_required=not options.get("no-wake"),
    )
    print(f"Speech recognition: {stt.name}")

    try:
        assistant.run()

    except KeyboardInterrupt:
        print()

    except VoiceUnavailable as error:
        print(error)

        return 1

    return 0


# ------------------------------------------------------------- connect


def _env_pairs(values) -> dict:
    out = {}

    for item in values or []:
        key, sep, value = item.partition("=")

        if not sep:
            raise SystemExit(f"Expected KEY=VALUE, got '{item}'")

        out[key] = value

    return out


def _secret_from(options, prompt: str) -> str | None:
    if options.get("token-env"):
        value = os.environ.get(options["token-env"][0])

        if not value:
            raise SystemExit(f"Environment variable {options['token-env'][0]} is empty")

        return value

    if options.get("token"):
        return options["token"][0]

    if sys.stdin.isatty():
        return getpass.getpass(prompt) or None

    return None


def cmd_connect(args: list[str]) -> int:
    from riya.connect.manager import ConnectionManager, split_command
    from riya.connect.store import KINDS, ConnectionStore

    store = ConnectionStore()
    action = args[0] if args else "list"
    rest = args[1:]

    if action == "list":
        data = store.load()

        if not data:
            print("No connections yet. Try: riya connect mcp add <name> <command-or-url>")

        for name, entry in data.items():
            target = entry.get("url") or entry.get("base_url") or entry.get("host") or entry.get("port") or " ".join(entry.get("command", []))
            print(f"{name:<16} {entry['kind']:<14} {target}")

        return 0

    if action == "remove":
        if not rest:
            print("Usage: riya connect remove <name>")

            return 2

        print("Removed." if store.remove(rest[0]) else f"No connection named '{rest[0]}'.")

        return 0

    if action == "test":
        if not rest:
            print("Usage: riya connect test <name>")

            return 2

        manager = ConnectionManager(store)

        try:
            ok, message = manager.test(rest[0])

        finally:
            manager.close()

        print(("OK: " if ok else "FAILED: ") + message)

        return 0 if ok else 1

    if action in KINDS and rest and rest[0] == "add":
        return _connect_add(store, action, rest[1:], split_command)

    print(
        "Usage: riya connect list | remove <name> | test <name>\n"
        "       riya connect mcp add [--env K=V] <name> <command args...>\n"
        "       riya connect mcp add <name> <url> [--header K=V] [--token T | --token-env VAR]\n"
        "       riya connect http add <name> <base-url> [--auth-header NAME] [--token T | --token-env VAR]\n"
        "       riya connect homeassistant add <name> <base-url> [--token T | --token-env VAR]\n"
        "       riya connect mqtt add <name> <host> [--port N] [--user U] [--token PASSWORD]\n"
        "       riya connect serial add <name> <port> [--baud N]"
    )

    return 2


def _connect_add(store, kind: str, args: list[str], split_command) -> int:
    valued = {"--env", "--header", "--token", "--token-env", "--auth-header", "--port", "--user", "--baud"}

    # A local MCP command carries its own --flags, so for it our options
    # must come before the command; everything else may put them anywhere.
    options, rest = _flags(args, valued, set(), stop_after=2 if kind == "mcp" else None)

    if kind == "mcp" and len(rest) >= 2 and rest[1].startswith(("http://", "https://")):
        options, rest = _flags(args, valued, set())

    if len(rest) < 2:
        print(f"Usage: riya connect {kind} add <name> <target>")

        return 2

    name, target = rest[0], " ".join(rest[1:])
    settings: dict = {}
    secret = None

    try:
        if kind == "mcp":
            if target.startswith(("http://", "https://")):
                settings["url"] = target
                settings["headers"] = _env_pairs(options.get("header"))

                if options.get("auth-header"):
                    settings["auth_header"] = options["auth-header"][0]

                secret = _secret_from(options, "Auth header value (blank for none): ") if (
                    options.get("token") or options.get("token-env")) else None

            else:
                # Already-split argv wins; a single quoted string is split here.
                settings["command"] = rest[1:] if len(rest) > 2 else split_command(target)
                settings["env"] = _env_pairs(options.get("env"))

        elif kind in ("http", "homeassistant"):
            settings["base_url"] = target

            if kind == "http":
                settings["auth_header"] = options.get("auth-header", ["Authorization"])[0]

            secret = _secret_from(options, "Access token / header value (blank for none): ")

        elif kind == "mqtt":
            settings["host"] = target
            settings["port"] = int(options.get("port", [1883])[0])

            if options.get("user"):
                settings["username"] = options["user"][0]
                secret = _secret_from(options, "MQTT password: ")

        elif kind == "serial":
            settings["port"] = target
            settings["baud"] = int(options.get("baud", [9600])[0])

        where = store.add(name, kind, settings, secret)

    except (ValueError, SystemExit) as error:
        print(f"Error: {error}")

        return 2

    note = f" (secret kept in the {where})" if secret else ""
    print(f"Added {kind} connection '{name}'{note}. Check it with: riya connect test {name}")

    return 0


# -------------------------------------------------------------- daemon


def cmd_daemon(args: list[str]) -> int:
    from riya.daemon.client import DaemonClient, DaemonError

    action = args[0] if args else "run"

    if action in ("status", "stop"):
        client = DaemonClient()

        try:
            if action == "status":
                print(json.dumps(client.request("GET", "/status"), indent=2))

            else:
                client.request("POST", "/stop", {})
                print("Stopping the daemon.")

        except DaemonError as error:
            print(error)

            return 1

        return 0

    if action != "run":
        print("Usage: riya daemon [run|status|stop]")

        return 2

    existing = DaemonClient()

    if existing.info and existing.is_running():
        print("The RIYA daemon is already running.")

        return 0

    from riya.agent.runtime import run_agent
    from riya.daemon.server import serve

    _init_config()

    def runner(goal, confirm, autonomous, on_event):
        return run_agent(goal, confirm, autonomous, on_event=on_event)

    serve(runner)

    return 0


def cmd_autostart(args: list[str]) -> int:
    from riya.daemon import autostart

    action = args[0] if args else "status"

    try:
        if action == "on":
            print(autostart.enable())

        elif action == "off":
            print(autostart.disable())

        elif action == "status":
            print("on" if autostart.status() else "off")

        else:
            print("Usage: riya autostart on|off|status")

            return 2

    except Exception as error:
        print(f"Error: {error}")

        return 1

    return 0


def cmd_schedule(args: list[str]) -> int:
    from riya.daemon.client import DaemonClient, DaemonError
    from riya.daemon.scheduler import Scheduler

    action = args[0] if args else "list"
    options, rest = _flags(args[1:], {"--every", "--cron"}, {"--autonomous"})
    client = DaemonClient()
    live = bool(client.info and client.is_running())
    local = Scheduler(lambda *a: None)

    try:
        if action == "list":
            items = client.request("GET", "/schedules") if live else local.load()

            for item in items:
                when = f"every {item['every_minutes']} min" if "every_minutes" in item else f"cron {item['cron']}"
                print(f"{item['name']:<16} {when:<18} {item['goal']}")

            if not items:
                print('No schedules. Example: riya schedule add tidy --every 60 "clear my downloads folder"')

            return 0

        if action == "add":
            if len(rest) < 2 or not (options.get("every") or options.get("cron")):
                print('Usage: riya schedule add <name> (--every MINUTES | --cron "m h d M w") [--autonomous] "<goal>"')

                return 2

            body = {"name": rest[0], "goal": " ".join(rest[1:]), "autonomous": bool(options.get("autonomous"))}

            if options.get("every"):
                body["every_minutes"] = int(options["every"][0])

            else:
                body["cron"] = options["cron"][0]

            if live:
                client.request("POST", "/schedules", body)

            else:
                local.add(body["name"], body["goal"], body.get("every_minutes"), body.get("cron"), body["autonomous"])

            print("Scheduled." + ("" if live else " (start the daemon with `riya daemon` so it runs.)"))

            return 0

        if action == "remove" and rest:
            removed = (client.request("DELETE", f"/schedules/{rest[0]}")["removed"] if live else local.remove(rest[0]))
            print("Removed." if removed else "No such schedule.")

            return 0

    except (DaemonError, ValueError) as error:
        print(f"Error: {error}")

        return 1

    print("Usage: riya schedule list | add ... | remove <name>")

    return 2


def cmd_brain(args: list[str]) -> int:
    from riya.ai.providers import KEY_ENV, NoBackendError, resolve_backend
    from riya.connect.secrets import set_secret

    _init_config()

    if args and args[0] == "key":
        if len(args) < 2 or args[1] not in KEY_ENV:
            print(f"Usage: riya brain key <{'|'.join(KEY_ENV)}>   (reads the key from a hidden prompt)")

            return 2

        value = getpass.getpass(f"{args[1]} API key: ").strip()

        if not value:
            print("No key entered.")

            return 1

        print(f"Saved in the {set_secret('ai.' + args[1], value)}.")

        return 0

    try:
        choice = resolve_backend()

    except NoBackendError as error:
        print(error)

        return 1

    print(f"Brain: {choice}")
    print(f"Native tool calling: {'yes' if choice.native_tools else 'no (JSON fallback)'}")

    return 0


def cmd_audit(args: list[str]) -> int:
    from riya.agent.audit import AuditLog

    count = int(args[0]) if args and args[0].isdigit() else 20

    for entry in AuditLog().tail(count):
        stamp = entry.pop("time", "")
        kind = entry.pop("event", "")
        print(f"{stamp} {kind:<14} {json.dumps(entry, default=str)[:200]}")

    return 0


HANDLERS = {
    "do": cmd_do,
    "voice": cmd_voice,
    "speak": cmd_speak,
    "connect": cmd_connect,
    "daemon": cmd_daemon,
    "autostart": cmd_autostart,
    "schedule": cmd_schedule,
    "brain": cmd_brain,
    "audit": cmd_audit,
}


def dispatch(argv: list[str]) -> int | None:
    """Run a top-level subcommand, or return None if argv is not one."""

    if len(argv) < 2 or argv[1] not in SUBCOMMANDS:
        return None

    try:
        return HANDLERS[argv[1]](argv[2:])

    except SystemExit as error:
        if isinstance(error.code, str):
            print(error.code)

            return 2

        return error.code or 0


def shell_command(name: str):
    """A shell command (`do ...`, `connect ...`) backed by the same handler."""

    def run(args=None):
        HANDLERS[name](list(args or []))

    run.__name__ = f"{name}_command"

    return run
