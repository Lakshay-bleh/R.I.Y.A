"""Named hardware profiles: pretend to be a different machine.

Work done on a big VM can be held to this laptop's limits: set `RIYA_HW_PROFILE=this-laptop` (or run
`riya models profile this-laptop`) and the router picks models for that machine, not the real one.
Nothing else changes, so what works on the VM works when it moves back.
"""

from __future__ import annotations

import json
import os

from riya.local.hardware import Machine, detect_machine

PROFILES: dict[str, Machine] = {
    "this-laptop": Machine("Linux", 8, 14.0, 4.0, "GeForce GTX 1650", disk_gb=150, profile="this-laptop"),
    "low-ram-pc": Machine("Linux", 2, 4.0, 0.0, "", disk_gb=100, profile="low-ram-pc"),
    "small": Machine("Linux", 8, 16.0, 4.0, "generic 4 GB card", disk_gb=200, profile="small"),
    "medium": Machine("Linux", 12, 32.0, 8.0, "generic 8 GB card", disk_gb=500, profile="medium"),
    "large": Machine("Linux", 16, 64.0, 24.0, "generic 24 GB card", disk_gb=1000, profile="large"),
    "xlarge": Machine("Linux", 32, 256.0, 80.0, "generic 80 GB card", disk_gb=2000, profile="xlarge"),
}


def _file():
    from riya.paths import riya_home

    return riya_home() / "models.json"


def load_state() -> dict:
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))

        return data if isinstance(data, dict) else {}

    except Exception:
        return {}


def save_state(**changes) -> dict:
    from riya.paths import write_text_atomic

    data = {**load_state(), **changes}
    data = {k: v for k, v in data.items() if v not in (None, "", {})}
    write_text_atomic(_file(), json.dumps(data, indent=2))

    return data


def forced_profile(env=None) -> str:
    """The profile name in force ('' = use the real machine). The environment wins over the saved choice."""

    env = os.environ if env is None else env
    name = (env.get("RIYA_HW_PROFILE") or load_state().get("profile") or "").strip().lower()

    return "" if name in ("", "auto", "off", "real") else name


def get_profile(name: str) -> Machine | None:
    machine = PROFILES.get((name or "").strip().lower())

    return Machine(**{**machine.__dict__}) if machine else None


def effective_machine(env=None, detect=detect_machine) -> Machine:
    """The machine the router plans for: the forced profile if any, else the real one."""

    name = forced_profile(env)

    if name:
        machine = get_profile(name)

        if machine is not None:
            return machine  # an unknown name falls through to the real machine (the daemon must never fail on a typo)

    return detect()
