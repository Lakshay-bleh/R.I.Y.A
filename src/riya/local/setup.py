"""`riya setup local` and `riya models`: get a hardware-matched local AI."""

from __future__ import annotations

import os
import subprocess
import sys

from riya.local import policy
from riya.local.catalog import ModelSpec, Plan, plan_for
from riya.local.hardware import Machine, detect_machine
from riya.local.ollama import OllamaClient, OllamaError, find_binary, install_command, start_server


def ask_yes(prompt: str, assume_yes: bool = False, input_fn=input) -> bool:
    if assume_yes:
        return True

    try:
        return input_fn(f"{prompt} [y/N] ").strip().lower() in ("y", "yes")

    except (EOFError, KeyboardInterrupt):
        return False


def show_plan(plan: Plan, installed: set[str], machine: Machine, out=print) -> list[ModelSpec]:
    out(f"This machine: {machine.describe()}")
    out("Models RIYA will use (all run locally, no account needed):")
    todo = []

    for spec in plan.specs():
        have = spec.ollama in installed or f"{spec.ollama}:latest" in installed
        out(f"  {spec.label()}  {'[installed]' if have else '[to download]'}")

        if not have:
            todo.append(spec)

    if todo:
        out(f"Download total: ~{sum(s.size_gb for s in todo):.1f} GB")

    return todo


def progress_printer(out=print):
    last = {"status": None, "pct": -1}

    def progress(status, done, total):
        pct = int(done * 100 / total) if total else -1

        if status != last["status"] or (pct >= 0 and pct // 10 != last["pct"] // 10):
            last.update(status=status, pct=pct)
            out(f"    {status}" + (f" {pct}%" if pct >= 0 else ""))

    return progress


def setup_local(args=None, machine=None, client=None, input_fn=input, out=print, runner=subprocess.run,
                which=None, plan_only=False, assume_yes=False) -> int:
    """Find or install Ollama, then pull the planned models after asking."""

    import shutil

    which = which or shutil.which
    machine = machine or detect_machine()
    client = client or OllamaClient()
    plan = plan_for(machine)

    if policy.is_offline():
        out("RIYA is offline (RIYA_OFFLINE), so nothing can be downloaded. Unset it to run setup.")

        return 1

    with policy.allow_network():
        if not client.running():
            binary = find_binary(which=which)

            if binary is None:
                cmd = install_command(machine, which)

                if cmd is None:
                    out("Ollama is not installed and I cannot install it automatically here.\n"
                        "Install it from https://ollama.com/download, then run `riya setup local` again.\n"
                        "(Or use the GGUF fallback: `riya setup local --gguf`.)")

                    return 1

                out("Ollama is not installed. I would run:  " + " ".join(cmd))

                if plan_only or not ask_yes("Install Ollama now?", assume_yes, input_fn):
                    return 1

                if runner(cmd).returncode != 0:
                    out("The Ollama installer failed. Install it manually from https://ollama.com/download.")

                    return 1

                binary = find_binary(which=which)

            if binary is None or not start_server(binary, client):
                out("Ollama is installed but did not start. Run `ollama serve` in another window and retry.")

                return 1

        installed = {m["name"] for m in client.models()}
        todo = show_plan(plan, installed, machine, out)

        if plan_only:
            return 0

        if not todo:
            out("Everything is already installed.")

            return 0

        if not ask_yes("Download these now?", assume_yes, input_fn):
            out("Skipped. Run `riya setup local` any time.")

            return 1

        for spec in todo:
            out(f"  Pulling {spec.ollama} ...")

            try:
                client.pull(spec.ollama, progress_printer(out))

            except OllamaError as error:
                out(f"    failed: {error}")

                if spec.role in ("chat",):
                    return 1

    out("Local AI is ready. Try:  riya do \"what is my battery\"")

    return 0


def setup_gguf(machine=None, out=print, input_fn=input, assume_yes=False, download=None) -> int:
    """Fallback for machines without Ollama: a GGUF file through llama.cpp."""

    machine = machine or detect_machine()
    spec = plan_for(machine).chat

    if not spec.gguf_repo:
        out("No GGUF fallback is listed for this machine.")

        return 1

    if policy.is_offline():
        out("RIYA is offline, so nothing can be downloaded.")

        return 1

    out(f"GGUF fallback for llama.cpp: {spec.gguf_repo}/{spec.gguf_file} (~{spec.size_gb / 1.6:.1f} GB)")

    if not ask_yes("Download it?", assume_yes, input_fn):
        return 1

    if download is None:
        from huggingface_hub import hf_hub_download as download

    from riya.ai.api import get_storage

    with policy.allow_network():
        path = download(repo_id=spec.gguf_repo, filename=spec.gguf_file)

    model = get_storage().store_from_path(path, name=os.path.splitext(spec.gguf_file)[0])
    out(f"Stored as '{model.name}'. RIYA will use it when Ollama is not available.")

    return 0


def has_any_model(client=None) -> bool:
    """True when some local model (Ollama chat model or stored GGUF) exists."""

    from riya.ai.providers import _chat_models

    client = client or OllamaClient()

    if client.running() and _chat_models([m["name"] for m in client.models()]):
        return True

    try:
        from riya.ai.api import get_storage

        return bool(get_storage().list_models())

    except Exception:
        return False


def maybe_first_run(input_fn=input, out=print, is_tty=None, client=None) -> bool:
    """On first start with no model: offer setup. Returns True if one is ready."""

    if has_any_model(client):
        return True

    is_tty = sys.stdin.isatty() if is_tty is None else is_tty

    if not is_tty or policy.is_offline():
        return False

    out("RIYA has no local AI model yet.")

    if ask_yes("Set one up now (free, runs on this computer)?", False, input_fn):
        return setup_local(input_fn=input_fn, out=out) == 0

    return False


def models_report(client=None, machine=None, out=print) -> int:
    client = client or OllamaClient()
    machine = machine or detect_machine()
    plan = plan_for(machine)
    out(f"Machine: {machine.describe()}")

    if client.running():
        out("Ollama: running")
        installed = client.models()

        for m in installed:
            out(f"  {m['name']:<32} {m['size_gb']:.1f} GB")

        names = {m["name"] for m in installed}

    else:
        out("Ollama: not running")
        names = set()

    out("Recommended for this machine:")

    for spec in plan.specs():
        have = spec.ollama in names or f"{spec.ollama}:latest" in names
        out(f"  {spec.label()}  {'ok' if have else 'missing (riya setup local)'}")

    try:
        from riya.ai.api import get_storage

        for model in get_storage().list_models():
            out(f"GGUF: {model.name}")

    except Exception:
        pass

    from riya.local.policy import cloud_enabled, is_offline

    out(f"Offline mode: {'on' if is_offline() else 'off'};  cloud models: {'on' if cloud_enabled() else 'off'}")

    return 0
