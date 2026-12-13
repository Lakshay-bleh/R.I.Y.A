"""`riya models ...`: what RIYA runs on this machine, and why. Plain words: docs/Models.md"""

from __future__ import annotations

USAGE = """Usage:
  riya models [list]            Installed models and what RIYA picks for each job on this machine
  riya models profile [name|off]  Pretend to be another machine (this-laptop, low-ram-pc, small, medium, large, xlarge)
  riya models recommend         What to download for the best results on this machine
  riya models pull <job>        Download the recommended model for a job (instant, light, heavy, vision, code, embed)
  riya models use <9b|name|auto>  Force the model for hard work (heavy); auto goes back to the hardware pick
  riya models benchmark [name ...]  Time installed models here; RIYA then prefers what was measured
Jobs: instant (tiny, kept warm), light (voice and quick answers), heavy (planning, hard questions),
vision (pictures), code, embed (meaning search). Details: docs/Models.md"""


def _machine(out=print):
    from riya.local.profiles import effective_machine, forced_profile

    machine = effective_machine()
    name = forced_profile()

    if name and not machine.profile:
        out(f"(Unknown hardware profile '{name}': using the real machine. See `riya models profile`.)")

    return machine


def show_list(client=None, machine=None, out=print) -> int:
    from riya.local.ollama import OllamaClient
    from riya.local.router import route_all, tier_of

    client = client or OllamaClient()
    machine = machine or _machine(out)
    running = client.running()
    installed = client.models() if running else []

    out(f"Machine: {machine.describe()}  [size class: {tier_of(machine)}]")

    if machine.profile:
        out(f"  Planning for the '{machine.profile}' profile, not this computer. Turn off: riya models profile off")

    out("Ollama: " + ("running" if running else "not running"))

    for m in installed:
        out(f"  {m['name']:<32} {m['size_gb']:.1f} GB")

    out("RIYA picks:")
    picks = route_all(machine, installed)

    for role, pick in picks.items():
        if pick.name:
            tag = " (chosen by hand)" if pick.forced else ""
            speed = f"~{pick.est_tps:.0f}/s {'measured' if pick.tps_source == 'measured' else 'est.'}" if role != "embed" else ""
            out(f"  {role:<8} {pick.name:<28} {pick.mode:<6} {speed}{tag}")
        else:
            out(f"  {role:<8} none installed fits" + (f"  -> riya models pull {role}  ({pick.pull})" if pick.pull else ""))

        if pick.note and (pick.forced or pick.pull):
            out(f"           {pick.note}")

    from riya.local.router import forced_model

    if forced_model("heavy") and not picks["heavy"].forced:
        out(f"  (heavy is set to {forced_model('heavy')} but not installed.)")

    return 0


def cmd_profile(args: list[str], out=print) -> int:
    from riya.local.profiles import PROFILES, forced_profile, save_state

    if not args:
        name = forced_profile()
        out(f"Profile in force: {name or 'none (real machine)'}")

        for key, m in PROFILES.items():
            out(f"  {key:<12} {m.ram_gb:.0f} GB RAM, " + (f"{m.vram_gb:.0f} GB GPU" if m.vram_gb else "no GPU"))

        return 0

    choice = args[0].lower()

    if choice in ("off", "auto", "real", "none"):
        save_state(profile="")
        out("Profile off: RIYA plans for this real computer.")

        return 0

    if choice not in PROFILES:
        out(f"Unknown profile '{choice}'. Choices: {', '.join(PROFILES)}")

        return 2

    save_state(profile=choice)
    out(f"RIYA now plans for the '{choice}' profile (RIYA_HW_PROFILE overrides this). Turn off: riya models profile off")

    return 0


def cmd_use(args: list[str], out=print) -> int:
    from riya.local import registry
    from riya.local.profiles import load_state, save_state

    if not args:
        forced = (load_state().get("force") or {}).get("heavy")
        out(f"Hard work uses: {forced or 'the hardware pick (auto)'}")

        return 0

    choice = args[0]

    if choice.lower() in ("auto", "off", "none"):
        save_state(force={k: v for k, v in (load_state().get("force") or {}).items() if k != "heavy"})
        out("Back to the hardware pick for hard work.")

        return 0

    name = registry.resolve_alias(choice) or choice
    save_state(force={**(load_state().get("force") or {}), "heavy": name})
    info = registry.find(name)
    out(f"Hard work (heavy) now uses {name} wherever it is installed.")

    if info and info.caveat:
        out("Note: " + info.caveat)

    return 0


def cmd_recommend(machine=None, client=None, out=print) -> int:
    from riya.local.ollama import OllamaClient
    from riya.local.router import choose, recommend, tier_of, PULL_CAP_GB

    machine = machine or _machine(out)
    client = client or OllamaClient()
    installed = client.models() if client.running() else []
    out(f"Machine: {machine.describe()}  [size class: {tier_of(machine)}, up to ~{PULL_CAP_GB[tier_of(machine)]:.0f} GB per model]")
    from riya.local import registry
    from riya.local.registry import model_key

    have = {model_key(m["name"]) for m in installed}
    todo = []

    for role in registry.ROLES:
        rec = recommend(role, machine, installed)

        if rec is None:
            continue

        status = "installed" if rec.key in have else f"to download (~{rec.size_gb:.1f} GB): riya models pull {role}"
        out(f"  {role:<8} {rec.name:<28} {status}")

        if rec.key not in have:
            todo.append(rec)

    if not todo:
        out("You already have the best fit for every job.")

    return 0


def cmd_pull(args: list[str], machine=None, client=None, out=print) -> int:
    from riya.local import registry
    from riya.local.ollama import OllamaClient, OllamaError
    from riya.local.router import recommend

    if not args or args[0] not in registry.ROLES:
        out("Say which job: " + ", ".join(registry.ROLES))

        return 2

    machine = machine or _machine(out)
    client = client or OllamaClient()
    rec = recommend(args[0], machine)

    if rec is None:
        out("Nothing in the table fits this machine for that job.")

        return 1

    if not client.running():
        out("The local model server (Ollama) is not running. Start it, then try again.")

        return 1

    if client.has(rec.name):
        out(f"{rec.name} is already installed.")

        return 0

    out(f"Downloading {rec.name} (~{rec.size_gb:.1f} GB) ...")
    from riya.local import policy
    from riya.local.setup import progress_printer

    try:
        with policy.allow_network():
            client.pull(rec.name, progress_printer(out))

    except OllamaError as error:
        out(f"Download failed: {error}")

        return 1

    out(f"Done. {rec.name} is ready.")

    return 0


def cmd_benchmark(args: list[str], machine=None, client=None, out=print) -> int:
    from riya.local import bench
    from riya.local.ollama import OllamaClient
    from riya.local.router import choose

    machine = machine or _machine(out)
    client = client or OllamaClient()

    if machine.profile:
        out(f"Timings only mean something on the real computer; you are on the '{machine.profile}' profile. Run `riya models profile off` first.")

        return 1

    if not client.running():
        out("The local model server (Ollama) is not running.")

        return 1

    keep = choose("instant", client.models(), machine).name
    out("Timing installed models one at a time (each is unloaded afterwards" + (f"; {keep} stays warm" if keep else "") + ") ...")
    bench.benchmark(client, machine, args or None, keep_warm=keep, out=out)
    out("Saved to ~/.riya/bench.json. `riya models list` now prefers measured speeds.")

    return 0


def cmd_models(args: list[str]) -> int:
    action = args[0] if args else "list"

    if action in ("list", "ls"):
        return show_list()

    if action == "profile":
        return cmd_profile(args[1:])

    if action == "use":
        return cmd_use(args[1:])

    if action == "recommend":
        return cmd_recommend()

    if action == "pull":
        return cmd_pull(args[1:])

    if action == "benchmark":
        return cmd_benchmark(args[1:])

    print(USAGE)

    return 0 if action in ("help", "-h", "--help") else 2
