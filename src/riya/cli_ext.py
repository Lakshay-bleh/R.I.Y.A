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

SUBCOMMANDS = {"do", "voice", "speak", "connect", "daemon", "autostart", "schedule", "brain", "audit",
               "setup", "models", "index", "ask", "skill", "secrets", "approvals", "changes", "auto", "devices",
               "mcp", "ui", "phone", "wake", "popup", "tools", "reach", "vault"}


def _init_config() -> None:
    try:
        from riya.core.config import initialize_config

        initialize_config()

    except Exception:
        pass


def cli_confirm(tool, arguments) -> bool:
    shown = ", ".join(f"{k}={v!r}" for k, v in arguments.items())
    label = f"{tool.name}({shown})" if arguments else tool.name
    preview = getattr(tool, "preview", None)

    if preview:
        try:
            print("\n  " + preview(arguments).replace("\n", "\n  "))
        except Exception:
            pass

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


def _apply_network_flags(options: dict) -> None:
    """--offline turns on the socket guard for this run."""

    from riya.local import policy

    if options.get("offline"):
        os.environ["RIYA_OFFLINE"] = "1"

    policy.enforce()


def cmd_do(args: list[str]) -> int:
    from riya.agent.runtime import run_agent
    from riya.ai.providers import NoBackendError, resolve_backend

    options, rest = _flags(args, {"--steps"}, {"--autonomous", "--local", "--cloud", "--offline"})
    goal = " ".join(rest).strip()

    if not goal:
        print('Usage: riya do [--autonomous] [--steps N] [--local] "<goal>"')

        return 2

    _init_config()
    _apply_network_flags(options)
    steps = int(options.get("steps", [12])[0])
    autonomous = True if options.get("autonomous") else None
    cloud = True if options.get("cloud") else None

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

    from riya.local.setup import maybe_first_run

    maybe_first_run()

    try:
        choice = resolve_backend(cloud=cloud)

    except NoBackendError as error:
        print(error)

        return 1

    print(f"Brain: {choice}")

    try:
        result = run_agent(goal, cli_confirm, autonomous, max_steps=steps, choice=choice, cloud=cloud, teach=not cloud)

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

    options, rest = _flags(args, {"--out"}, set())
    text = " ".join(rest).strip()

    if not text:
        print("Usage: speak [--out file.wav] <text>")

        return 2

    _init_config()

    if options.get("out"):
        ok = TextToSpeech(setting("tts_engine", "auto")).synthesize_to_file(text, options["out"][0])
        print(f"Wrote {options['out'][0]}" if ok else "Could not write audio: run `riya setup voice` (Piper) first.")

        return 0 if ok else 1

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

    options, _ = _flags(args, {"--wake", "--ptt", "--stt"}, {"--no-wake", "--autonomous", "--cloud", "--offline"})
    _init_config()
    from riya.voice.stt import WAKE_ALIASES

    wake = options.get("wake", [setting("wake_word", "riya")])
    # Small speech models mishear "Riya" (often as "Rhea"): accept the known variants.
    wake = [alias for word in wake for alias in WAKE_ALIASES.get(word.lower(), [word])]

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

    _apply_network_flags(options)
    tts = TextToSpeech(setting("tts_engine", "auto"))
    autonomous = True if options.get("autonomous") else None
    cloud = True if options.get("cloud") else None
    detector = None

    from riya.voice.setup_check import make_wake_detector

    detector = make_wake_detector(wake)

    from riya.daemon.client import DaemonClient

    client = DaemonClient()
    use_daemon = bool(client.info and client.is_running())

    def run_goal(goal, confirm):
        quiet = lambda kind, **data: None

        if use_daemon:
            return client.run_goal(goal, confirm, bool(autonomous), quiet)

        return run_agent(goal, confirm, autonomous, on_event=quiet, cloud=cloud)

    from riya.approvals import approvals
    from riya.voice.assistant import HoldAnnouncer

    guard = approvals()

    def with_service(action):
        from riya.agent.toolset import build_tool_service
        from riya.connect.manager import ConnectionManager

        manager = ConnectionManager()

        try:
            return action(build_tool_service(connections=manager))

        finally:
            manager.close()

    def approver(hold_id):
        hold = with_service(lambda service: guard.approve(hold_id, service))

        return "Done." if hold["status"] == "applied" else f"It {hold['status']}: {hold['result'][:80]}"

    assistant = VoiceAssistant(
        stt, tts, mic, run_goal, wake_words=wake, hotkey_wait=hotkey, wake_required=not options.get("no-wake"),
        wake_detector=detector, guard=guard, approver=approver,
        undoer=lambda change_id: with_service(lambda service: guard.undo(change_id, service)),
    )
    announcer = HoldAnnouncer(guard, assistant.say)
    announcer.start()
    print(f"Speech recognition: {stt.name}; wake word: {'offline keyword spotter' if detector else 'speech recogniser'}")

    try:
        assistant.run()

    except KeyboardInterrupt:
        print()

    except VoiceUnavailable as error:
        print(error)

        return 1

    finally:
        announcer.stop()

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

    if action in ("skip", "unskip"):
        if len(rest) < 2:
            print(f"Usage: riya connect {action} <name> <tool> [<tool> ...]")

            return 2

        try:
            skipped = store.skip_tools(rest[0], rest[1:], skip=action == "skip")

        except KeyError:
            print(f"No connection named '{rest[0]}'.")

            return 1

        print(f"Left out of '{rest[0]}': " + (", ".join(skipped) or "nothing"))

        return 0

    from riya import cli_more

    extra = cli_more.connect_extra(action, rest)

    if extra is not None:
        return extra

    if action == "mcp" and rest and rest[0] in ("catalog", "install", "status", "restart"):
        return cli_more.mcp_cmd(rest)

    if action in KINDS and rest and rest[0] == "add":
        return _connect_add(store, action, rest[1:], split_command)

    print(
        "Usage: riya connect list | remove <name> | test <name> | skip|unskip <name> <tool>...\n"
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
    lan = "--lan" in args
    args = [a for a in args if a != "--lan"]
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

    from riya.connect.manager import ConnectionManager

    manager = ConnectionManager()

    def runner(goal, confirm, autonomous, on_event, fast=False, gate=None, inbox=None):
        # voice requests: the small model, and no second "did it work?" model call (the user hears the result)
        return run_agent(goal, confirm, autonomous, on_event=on_event, connections=manager, small=fast, self_check=False if fast else None, gate=gate, inbox=inbox, teach=True)

    serve(runner, lan=lan, manager=manager)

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

    options, _ = _flags(args, set(), {"--cloud", "--offline"})
    _apply_network_flags(options)

    try:
        choice = resolve_backend(cloud=True if options.get("cloud") else None)

    except NoBackendError as error:
        print(error)

        return 1

    from riya.local.policy import cloud_enabled, is_offline

    print(f"Brain: {choice}")
    print(f"Cloud models: {'on' if cloud_enabled(True if options.get('cloud') else None) else 'off'}; "
          f"offline mode: {'on' if is_offline() else 'off'}")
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


def cmd_setup(args: list[str]) -> int:
    from riya.local import setup as local_setup

    target = args[0] if args else "local"
    options, rest = _flags(args[1:], set(), {"--yes", "--plan", "--gguf"})
    _init_config()

    if target == "local":
        if options.get("gguf"):
            return local_setup.setup_gguf(assume_yes=bool(options.get("yes")))

        return local_setup.setup_local(plan_only=bool(options.get("plan")), assume_yes=bool(options.get("yes")))

    if target == "voice":
        from riya.local.voice_setup import setup_voice

        return setup_voice(assume_yes=bool(options.get("yes")))

    if target == "languages":
        from riya.local.languages import setup_languages

        return setup_languages(rest, assume_yes=bool(options.get("yes")))

    print("Usage: riya setup local [--plan] [--yes] [--gguf]  |  riya setup voice [--yes]  |  riya setup languages [hi ta ...] [--yes]")

    return 2


def cmd_models(args: list[str]) -> int:
    from riya.cli_models import cmd_models as run

    _init_config()

    return run(args)


def _local_chat(cloud=None):
    """A `chat(messages) -> str` over the chosen (local by default) brain."""

    from riya.ai.generation import GenerationConfig
    from riya.ai.providers import resolve_backend

    choice = resolve_backend(cloud=cloud)

    def chat(messages):
        return choice.backend.chat(messages, GenerationConfig(temperature=0.1, max_tokens=500)).text

    return chat


def cmd_index(args: list[str]) -> int:
    from riya.local import policy
    from riya.local.embeddings import default_embedder
    from riya.local.index import FileIndex

    options, rest = _flags(args, {"--name"}, set())
    _init_config()
    policy.enforce()

    if not rest:
        print("Usage: riya index <folder> [--name NAME]")

        return 2

    index = FileIndex(options.get("name", ["default"])[0], default_embedder())

    try:
        info = index.add_folder(rest[0])

    except FileNotFoundError as error:
        print(error)

        return 1

    print(f"Indexed {info['files']} new/changed file(s) ({info['unchanged']} unchanged); "
          f"{info['chunks']} chunks; search mode: {info['mode']}")

    return 0


def cmd_ask(args: list[str]) -> int:
    from riya.local import policy
    from riya.local.embeddings import default_embedder
    from riya.local.index import FileIndex

    options, rest = _flags(args, {"--name"}, {"--cloud", "--offline"})
    _init_config()
    _apply_network_flags(options)
    question = " ".join(rest).strip()

    if not question:
        print('Usage: riya ask "<question about your files>" [--name NAME]')

        return 2

    index = FileIndex(options.get("name", ["default"])[0], default_embedder())

    if not index.data["chunks"]:
        print("Nothing is indexed yet. Run: riya index <folder>")

        return 1

    from riya.ai.providers import NoBackendError

    try:
        result = index.ask(question, _local_chat(True if options.get("cloud") else None))

    except NoBackendError as error:
        print(error)

        return 1

    print(result["answer"])

    if result["sources"]:
        print("\nSources:\n  " + "\n  ".join(result["sources"]))

    return 0


def cmd_skill(args: list[str]) -> int:
    from riya.agent.runtime import run_skill
    from riya.agent.skills import SkillError, SkillStore

    store = SkillStore()
    action = args[0] if args else "list"
    options, rest = _flags(args[1:], set(), {"--autonomous", "--cloud", "--offline"})
    _init_config()
    _apply_network_flags(options)

    try:
        if action == "list":
            skills = store.all()

            for name, skill in skills.items():
                print(f"{name:<20} v{skill['version']}  {len(skill['steps'])} steps  runs {skill['runs']} "
                      f"(failed {skill['failures']})  {skill['goal']}")

            if not skills:
                print("No skills yet. After a successful `riya do ...`, run: riya skill save <name>")

            return 0

        if action == "save" and rest:
            skill = store.save_last(rest[0])
            print(f"Saved skill '{rest[0]}' ({len(skill['steps'])} steps). Rerun it with: riya skill run {rest[0]}")

            return 0

        if action == "show" and rest:
            skill = store.get(rest[0])
            print(f"{rest[0]}: {skill['goal']}")

            for i, step in enumerate(skill["steps"], 1):
                print(f"  {i}. {step['tool']}({json.dumps(step['arguments'])})")

            return 0

        if action == "delete" and rest:
            print("Deleted." if store.delete(rest[0]) else "No such skill.")

            return 0

        if action == "run" and rest:
            params = _env_pairs(rest[1:])
            outcome = run_skill(rest[0], params, cli_confirm, True if options.get("autonomous") else None,
                                cloud=True if options.get("cloud") else None)
            print(outcome["summary"] + (" (the routine was repaired and updated)" if outcome["repaired"] else ""))

            return 0 if outcome["ok"] else 1

    except SkillError as error:
        print(error)

        return 1

    print("Usage: riya skill list | save <name> | run <name> [key=value ...] | show <name> | delete <name>")

    return 2


def cmd_tools(args: list[str]) -> int:
    """riya tools mine | show <name> | run <name> [k=v ...] | delete <name>: the tools RIYA made for itself."""

    from riya.forge import Forge, ForgeError

    forge = Forge()
    action = args[0] if args else "mine"

    try:
        if action in ("mine", "list"):
            tools = forge.mine()

            for m in tools:
                state = "approved" if m.get("approved") else ("tested" if m.get("tested") else "FAILED TEST")
                extra = ", ".join(x for x in ("network" if m.get("network") else "", "changes system" if m.get("changes_system") else "") if x)
                print(f"{m['name']:<24} {state:<9} runs {m.get('runs', 0):<3} {m['description']}" + (f"  [{extra}]" if extra else ""))

            if not tools:
                print("No tools of my own yet. When no tool fits a goal, the agent writes one and it shows up here.")

            return 0

        if action == "show" and len(args) > 1:
            print(json.dumps(forge.meta(args[1]), indent=2))
            print(forge._code_path(args[1]).read_text(encoding="utf-8"))

            return 0

        if action == "delete" and len(args) > 1:
            print("Deleted." if forge.delete(args[1]) else "No such tool.")

            return 0

        if action == "new" and len(args) > 1:
            from riya.tool_templates import TEMPLATES

            name = args[1]
            kind = next((a[2:] for a in args[2:] if a.startswith("--")), "basic")

            if kind not in TEMPLATES:
                print(f"Unknown kind '{kind}'. Choose one of: {', '.join(TEMPLATES)}.")

                return 2

            code, props, network, changes = TEMPLATES[kind]
            result = forge.create(name, f"My {kind} tool (edit it)", code.strip(), parameters=props,
                                  network=network, changes_system=changes)
            print(f"Created {forge._code_path(name)}")
            print(f"        {forge._meta_path(name)}")
            print("Edit the run() function, then test it:  riya tools run " + name + "".join(f" {k}=..." for k in props))
            print("It shows in `riya tools mine` and the agent can use it; the first real run asks you to approve.")

            return 0 if result.get("tested") else 1

        if action == "learn":
            from riya.apptools import learn

            target = " ".join(a for a in args[1:] if not a.startswith("--"))

            if target:
                print(learn.announcement(learn.learn_named(target)))
            elif "--all" in args:
                done = learn.learn_everything()
                print("\n".join(learn.announcement(d) for d in done) or "Nothing found to learn.")
            else:
                found = learn.scan(force=True, announce=print)

                if found["baseline"]:
                    print("Noted what is installed. From now on each new program gets tools automatically; `riya tools learn <name>` learns one now, `riya tools learn --all` learns all you installed by hand.")
                elif not found["learned"]:
                    print("Nothing new has been installed since I last looked.")

                for gone in found["forgot"]:
                    print(f"Forgot {gone} (it was uninstalled).")

            return 0

        if action == "learned":
            from riya.apptools import learn

            packs = learn.load_learned()

            for app, pack in packs.items():
                print(f"{app:<20} {pack['kind']:<4} {len(pack['tools'])} tools  from {pack['source']}")

            if not packs:
                print("Nothing learned yet. `riya tools learn` looks for new software; `riya tools learn <name>` learns one program now.")

            return 0

        if action == "forget" and len(args) > 1:
            from riya.apptools import learn

            print("Forgotten." if learn.forget(args[1]) else "I had learned nothing for that.")

            return 0

        if action == "run" and len(args) > 1:
            values = dict(a.split("=", 1) for a in args[2:] if "=" in a)
            print(json.dumps(forge.run(args[1], **values), indent=2, default=str))

            return 0

    except ForgeError as error:
        print(error)

        return 1

    print("Usage: riya tools new <name> [--api|--file|--basic] | mine | show <name> | run <name> [key=value ...] | delete <name>")

    return 2


def _more(name):
    def handler(args):
        from riya import cli_more

        return getattr(cli_more, name)(args)

    return handler


HANDLERS = {
    "secrets": _more("cmd_secrets"),
    "approvals": _more("cmd_approvals"),
    "changes": _more("cmd_changes"),
    "auto": _more("cmd_auto"),
    "devices": _more("cmd_devices"),
    "mcp": _more("cmd_mcp"),
    "ui": _more("cmd_ui"),
    "phone": _more("cmd_phone"),
    "reach": lambda args: __import__("riya.cli_reach", fromlist=["cmd_reach"]).cmd_reach(args),
    "vault": lambda args: __import__("riya.cli_vault", fromlist=["cmd_vault"]).cmd_vault(args),
    "wake": _more("cmd_wake"),
    "popup": _more("cmd_popup"),
    "setup": cmd_setup,
    "models": cmd_models,
    "index": cmd_index,
    "ask": cmd_ask,
    "skill": cmd_skill,
    "tools": cmd_tools,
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
