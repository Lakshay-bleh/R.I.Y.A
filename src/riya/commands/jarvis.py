"""jarvis / ask: the autonomous assistant."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

USAGE = """\
Usage:
  jarvis                       talk to RIYA (typed)
  jarvis --voice               hands-free: wake word "Riya", spoken replies
  jarvis --speak               typed input, spoken replies
  jarvis ui [--port N] [--no-open]  web console: chat, live steps, approve/deny buttons
  jarvis status                what is configured and available
  jarvis models                local models found, and which does what
  jarvis pull <model>          download a model through Ollama
  jarvis config [key [value]]  show or change settings
  jarvis tools                 list everything RIYA can do, with its approval level
  jarvis remind <when> <what>  in 10m | at 18:30 | every 30m | daily 07:30
  jarvis tasks                 list scheduled tasks
  jarvis cancel <id>           cancel a scheduled task
  jarvis audit [n]             show the last n things RIYA did
  jarvis autostart on|off      start RIYA at login
  ask <request...>             do one thing and exit"""


def _short(value, limit=60) -> str:
    text = repr(value)

    return text if len(text) <= limit else text[: limit - 3] + "..."


# Arguments that are code or commands to be run: always shown in full.
FULL_VIEW = {"code": "skills.create", "script": "browser.eval", "command": None}


def confirm_on_terminal(tool, arguments) -> bool:
    detail = ", ".join(f"{k}={_short(v)}" for k, v in arguments.items())
    print()

    for key, value in arguments.items():
        # Never ask for approval of something that was truncated on screen.
        if isinstance(value, str) and len(value) > 60 and (key in FULL_VIEW or tool.name.startswith("skills.")):
            print(f"  --- {key} ---")
            print("\n".join("  | " + line for line in value.splitlines()))
            print("  ---")
    answer = input(f"  Allow {tool.name}({detail})? [y/N] ")

    return answer.strip().lower() in ("y", "yes")


def print_event(kind, payload) -> None:
    if kind != "tool":
        return

    detail = ", ".join(f"{k}={_short(v, 30)}" for k, v in payload["arguments"].items())
    mark = "ok" if payload["success"] else "failed"
    print(f"  . {payload['tool']}({detail}) -> {mark}", flush=True)


def _build(settings=None):
    from riya.jarvis.assistant import Jarvis, make_memory
    from riya.jarvis.settings import load_settings

    settings = settings or load_settings()

    return Jarvis(settings, memory=make_memory())


def _banner(jarvis) -> None:
    settings = jarvis.settings
    parts = [f"Brain: {jarvis.brain.name}"]

    if jarvis.vision is not None:
        parts.append(f"Vision: {jarvis.vision.model.id}")
    elif jarvis.brain.vision:
        parts.append("Vision: same model")

    if jarvis.fast is not jarvis.brain:
        parts.append(f"Background: {jarvis.fast.name}")

    print(f"RIYA online (fully local). {'. '.join(parts)}. Autonomy: {settings.autonomy}. "
          f"{len(jarvis.tools.list_tools())} tools"
          f"{', smart home connected' if settings.ha_url and settings.ha_token else ''}.")


def run_ui(args: list[str]) -> None:
    """Serve the web console until Ctrl-C."""

    from riya.jarvis.hud import Hud, load_token

    port, opens = 8765, True
    rest = list(args)

    while rest:
        flag = rest.pop(0)

        if flag == "--port" and rest and rest[0].isdigit():
            port = int(rest.pop(0))
        elif flag == "--no-open":
            opens = False
        elif flag == "--new-token":
            load_token(new=True)
        else:
            raise RuntimeError("Usage: jarvis ui [--port N] [--no-open] [--new-token]")

    jarvis = _build()
    jarvis.start_background()

    try:
        hud = Hud(jarvis, port=port)
    except OSError as error:
        raise RuntimeError(f"Could not listen on port {port}: {error}")

    hud.start()
    _banner(jarvis)
    print(f"Console: {hud.url}\nKeep that link private: it signs a browser in. Ctrl-C to stop.")

    if opens:
        try:
            import webbrowser

            webbrowser.open(hud.url)
        except Exception:
            pass

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print()
    finally:
        hud.stop()
        jarvis.stop_background()


def run_text(speak: bool = False) -> None:
    jarvis = _build()
    agent = jarvis.new_agent(confirm=confirm_on_terminal, on_event=print_event)
    jarvis.start_background()

    _banner(jarvis)
    print("Type /exit to leave, /clear to forget this conversation.\n")

    try:
        while True:
            try:
                message = input("You: ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return

            if not message:
                continue

            if message == "/exit":
                return

            if message == "/clear":
                agent.reset()
                print("Cleared.\n")
                continue

            try:
                result = agent.run(message)
            except KeyboardInterrupt:
                print("\nInterrupted.\n")
                continue

            print(f"RIYA: {result.answer}\n")

            if speak and jarvis.speaker.available():
                jarvis.speaker.speak(result.answer)
    finally:
        jarvis.stop_background()


def run_voice() -> None:
    from riya.jarvis.models import hardware_budget
    from riya.jarvis.voice import (
        MicListener,
        VoiceSession,
        WhisperTranscriber,
        choose_stt_model,
        voice_requirements,
    )

    missing = voice_requirements()

    if missing:
        print("Voice input needs: pip install " + " ".join(missing))
        return

    jarvis = _build()
    settings = jarvis.settings
    budget = hardware_budget()

    if not jarvis.speaker.available():
        print("No speech engine found (Piper voice, espeak-ng, say, or Windows speech). "
              "Replies will only be printed.")

    accurate_name = settings.stt_model if settings.stt_model != "auto" else choose_stt_model(
        budget, settings.language)
    accurate = WhisperTranscriber(accurate_name, settings.language, budget.gpu)
    wake = accurate if settings.wake_model == accurate_name else WhisperTranscriber(
        settings.wake_model, settings.language, False)

    print(f"Speech recognition: {accurate_name} (wake word: {settings.wake_model}). Calibrating...")
    listener = MicListener(accurate, wake, settings.wake_words)
    listener.calibrate()

    agent = jarvis.new_agent(on_event=print_event)
    session = VoiceSession(
        agent,
        listener,
        jarvis.speaker,
        wake_words=settings.wake_words,
        follow_up_s=settings.follow_up_seconds,
        on_text=lambda text: print(f"RIYA: {text}"),
        barge_in=settings.barge_in,
    )

    jarvis.start_background()
    _banner(jarvis)
    print(f"Listening. Say \"{settings.wake_words[0].title()}\" and a request. Ctrl-C to quit.")

    try:
        session.run()
    except KeyboardInterrupt:
        print()
    finally:
        jarvis.stop_background()


def run_ask(words: list[str]) -> int:
    if not words:
        print("Usage: ask <request>")
        return 2

    jarvis = _build()
    agent = jarvis.new_agent(confirm=confirm_on_terminal, on_event=print_event)
    result = agent.run(" ".join(words))
    print(result.answer)

    return 0 if result.stopped == "done" else 1


def show_status() -> None:
    from riya.jarvis.models import choose_roles, discover, hardware_budget
    from riya.jarvis.settings import load_settings, redacted, settings_path
    from riya.jarvis.voice import Speaker, voice_requirements
    from riya.tools.builtin.desktop import current_os

    settings = load_settings()
    speaker = Speaker(settings.tts_command, settings.piper_voice)
    missing = voice_requirements()
    budget = hardware_budget()
    roles = choose_roles(discover(settings), budget, settings)

    def name(model):
        return model.label() if model else "none found"

    print(f"OS:            {current_os()}")
    print(f"Hardware:      {budget.ram_mb / 1000:.0f} GB RAM, "
          f"{'GPU ' + format(budget.vram_mb / 1000, '.0f') + ' GB' if budget.gpu else 'no GPU'}, {budget.cores} cores")
    print(f"Brain:         {name(roles.brain)}")
    print(f"Vision:        {name(roles.vision)}")
    print(f"Background:    {name(roles.fast)}")
    print(f"Memory search: {roles.embed.id + ' (semantic)' if roles.embed else 'word overlap (no embedding model)'}")
    print(f"Autonomy:      {settings.autonomy}")
    print(f"Smart home:    {'configured' if settings.ha_url and settings.ha_token else 'not configured (jarvis config ha_url / ha_token)'}")
    print(f"Speech out:    {'available' if speaker.available() else 'no engine found'}")
    print(f"Voice input:   {'ready' if not missing else 'needs pip install ' + ' '.join(missing)}")
    print(f"Screen/input:  {'pyautogui present' if _has('pyautogui') else 'pyautogui missing'}")
    print(f"Settings file: {settings_path()}")

    for note in roles.notes:
        print(f"Note: {note}")

    print()
    print(json.dumps(redacted(settings), indent=2))


def show_models() -> None:
    from riya.jarvis.models import (
        choose_roles, discover, hardware_budget, need_mb, recommend, score_chat,
    )
    from riya.jarvis.settings import load_settings

    settings = load_settings()
    budget = hardware_budget()
    models = discover(settings)
    roles = choose_roles(models, budget, settings)

    print(f"Hardware: {budget.ram_mb / 1000:.0f} GB RAM, "
          f"{'GPU ' + format(budget.vram_mb / 1000, '.0f') + ' GB' if budget.gpu else 'CPU only'}; "
          f"a model may use about {budget.capacity_mb / 1000:.1f} GB.\n")

    if not models:
        print("No local models found.\nInstall some with Ollama (https://ollama.com):")

        for role, name, why in recommend(budget):
            print(f"  ollama pull {name:<18} # {role}: {why}")

        print("\nOr put .gguf files in ~/.riya/models. LM Studio, llama.cpp server, vLLM and Jan are detected too.")
        return

    chosen: dict[str, list[str]] = {}

    for role, picked in (("brain", roles.brain), ("vision", roles.vision),
                         ("background", roles.fast), ("memory", roles.embed)):
        if picked:
            chosen.setdefault(picked.key, []).append(role)

    for model in sorted(models, key=lambda m: score_chat(m, budget), reverse=True):
        abilities = ",".join(a for a, on in (("tools", model.tools), ("vision", model.vision),
                                              ("embed", model.embedding)) if on) or "-"
        fit = "ok" if need_mb(model) <= budget.capacity_mb else "too big"
        role = "+".join(chosen.get(model.key, []))
        print(f"  {model.id:<34} {model.kind:<7} {abilities:<13} {fit:<8} {role}")

    for note in roles.notes:
        print(f"\nNote: {note}")

    wanted = [(r, n, w) for r, n, w in recommend(budget)
              if not any(n.split(":")[0] in m.id for m in models)]

    if wanted:
        print("\nWould improve things:")

        for role, name, why in wanted:
            print(f"  ollama pull {name:<18} # {role}: {why}")


def pull_model(args: list[str]) -> None:
    from riya.jarvis.models import _ollama_host
    from riya.jarvis.transports import TransportError, ollama_pull

    if not args:
        print("Usage: jarvis pull <model>   e.g. jarvis pull qwen3:8b")
        return

    last = {"status": ""}

    def progress(status, done, total):
        if total and done is not None:
            print(f"\r  {status} {done * 100 // total}%   ", end="", flush=True)
        elif status != last["status"]:
            print(f"\n  {status}", end="", flush=True)

        last["status"] = status

    try:
        ollama_pull(_ollama_host(), args[0], progress)
        print(f"\nPulled {args[0]}.")
    except TransportError as error:
        print(f"\nError: {error}")
    except Exception as error:
        print(f"\nCould not reach Ollama ({error}). Is it installed and running?")


def _has(module: str) -> bool:
    try:
        __import__(module)
        return True
    except (Exception, SystemExit):  # pyautogui exits when tkinter is missing
        return False


def config_command(args: list[str]) -> None:
    from riya.jarvis.settings import load_settings, redacted, save_setting

    if not args:
        print(json.dumps(redacted(load_settings()), indent=2))
        return

    if len(args) == 1:
        data = redacted(load_settings())
        print(data.get(args[0], f"Unknown setting '{args[0]}'"))
        return

    try:
        save_setting(args[0], " ".join(args[1:]))
        print(f"{args[0]} saved.")
    except (KeyError, ValueError) as error:
        print(f"Error: {error}")


def list_tools() -> None:
    jarvis = _build()
    from riya.tools.safety import risk_of

    for tool in sorted(jarvis.tools.list_tools(), key=lambda t: t.name):
        tags = set(tool.metadata.tags)
        flag = (
            "confirm every time" if "always-confirm" in tags
            else "asks (dangerous)" if risk_of(tool).value == "dangerous"
            else "asks per website" if "per-site" in tags
            else "asks once" if "needs-consent" in tags
            else ""
        )
        print(f"  {tool.name:<22} {flag:<20} {tool.description[:60]}")


def schedule_command(sub: str, args: list[str]) -> None:
    from riya.jarvis.scheduler import Scheduler, parse_when

    scheduler = Scheduler()

    if sub == "remind":
        try:
            kwargs, rest = parse_when(args)

            if not rest:
                raise ValueError("What should I remind you about?")

            task = scheduler.add(" ".join(rest), **kwargs)
        except ValueError as error:
            print(f"Error: {error}")
            return

        print(f"Scheduled: {task.describe()}")
        print("(Reminders fire while `jarvis` or `jarvis --voice` is running.)")
    elif sub == "tasks":
        tasks = scheduler.list()
        print("\n".join(t.describe() for t in tasks) if tasks else "No scheduled tasks.")
    elif sub == "cancel":
        print("Cancelled." if args and scheduler.cancel(args[0]) else "No such task.")


def show_audit(args: list[str]) -> None:
    from riya.jarvis.audit import AuditLog

    count = int(args[0]) if args and args[0].isdigit() else 20

    for entry in AuditLog().tail(count):
        if entry["event"] == "tool":
            ok = "ok" if entry.get("success") else "FAILED"
            print(f"{entry['ts']}  {entry['tool']}({entry.get('arguments')}) {ok} [{entry.get('approved')}]")
        elif entry["event"] == "goal":
            print(f"{entry['ts']}  GOAL  {entry.get('goal')}")


# -- autostart ---------------------------------------------------------

def autostart_target(system: str, home: Path, python: str) -> tuple[Path, str, str]:
    """(file path, file content, command that enables it)."""

    command = f'"{python}" -m riya jarvis --voice'

    if system == "linux":
        path = home / ".config/systemd/user/riya.service"
        content = (
            "[Unit]\nDescription=RIYA assistant\nAfter=graphical-session.target\n\n"
            f"[Service]\nExecStart={python} -m riya jarvis --voice\nRestart=on-failure\n\n"
            "[Install]\nWantedBy=default.target\n"
        )
        return path, content, "systemctl --user enable --now riya.service"

    if system == "mac":
        path = home / "Library/LaunchAgents/com.riya.assistant.plist"
        content = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<plist version="1.0"><dict>'
            "<key>Label</key><string>com.riya.assistant</string>"
            f"<key>ProgramArguments</key><array><string>{python}</string>"
            "<string>-m</string><string>riya</string><string>jarvis</string>"
            "<string>--voice</string></array>"
            "<key>RunAtLoad</key><true/><key>KeepAlive</key><true/>"
            "</dict></plist>\n"
        )
        return path, content, f"launchctl load {path}"

    appdata = os.environ.get("APPDATA", str(home / "AppData/Roaming"))
    path = Path(appdata) / "Microsoft/Windows/Start Menu/Programs/Startup/riya.cmd"

    return path, f"@echo off\r\nstart \"RIYA\" /min {command}\r\n", "(starts at next login)"


def autostart(args: list[str]) -> None:
    from riya.tools.builtin.desktop import current_os

    if not args or args[0] not in ("on", "off"):
        print("Usage: jarvis autostart on|off")
        return

    path, content, enable = autostart_target(current_os(), Path.home(), sys.executable)

    if args[0] == "off":
        path.unlink(missing_ok=True)
        print(f"Removed {path}")
        return

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    print(f"Wrote {path}")
    print(f"Enable it with: {enable}")


# -- entry points ------------------------------------------------------

def jarvis_command(args=None) -> int:
    args = list(args or [])

    try:
        if not args:
            run_text()
        elif args[0] in ("--voice", "voice"):
            run_voice()
        elif args[0] in ("--speak", "speak"):
            run_text(speak=True)
        elif args[0] == "ui":
            run_ui(args[1:])
        elif args[0] == "status":
            show_status()
        elif args[0] == "models":
            show_models()
        elif args[0] == "pull":
            pull_model(args[1:])
        elif args[0] == "config":
            config_command(args[1:])
        elif args[0] == "tools":
            list_tools()
        elif args[0] in ("remind", "tasks", "cancel"):
            schedule_command(args[0], args[1:])
        elif args[0] == "audit":
            show_audit(args[1:])
        elif args[0] == "autostart":
            autostart(args[1:])
        elif args[0] in ("help", "--help", "-h"):
            print(USAGE)
        else:
            print(USAGE)
            return 2
    except RuntimeError as error:
        print(f"Error: {error}")
        return 1

    return 0


def ask_command(args=None) -> int:
    try:
        return run_ask(list(args or []))
    except RuntimeError as error:
        print(f"Error: {error}")
        return 1


# The shell prints whatever a command returns, so these return nothing.
def jarvis_shell(args=None) -> None:
    jarvis_command(args)


def ask_shell(args=None) -> None:
    ask_command(args)
