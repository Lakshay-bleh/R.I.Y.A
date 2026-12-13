"""Opt-in speed test of the models you have installed. Results go to ~/.riya/bench.json and the router
prefers what was measured over its own estimate. Numbers belong to the machine they were measured on."""

from __future__ import annotations

import json
import time

from riya.local import registry
from riya.local.registry import model_key
from riya.local.router import _fingerprint, fit, installed_candidates, load_bench

PROMPT = "Count from one to twelve in words, separated by commas."


def run_one(client, name: str, ctx: int = 2048, tokens: int = 48) -> dict:
    """Cold load, first token and steady speed for one model. Leaves it loaded (the caller unloads)."""

    opts = {"num_predict": tokens, "temperature": 0, "num_ctx": ctx}
    started = time.time()
    first = client.chat(name, [{"role": "user", "content": PROMPT}], options=opts, keep_alive="5m", timeout=900)
    wall = time.time() - started
    second = client.chat(name, [{"role": "user", "content": PROMPT}], options=opts, keep_alive="5m", timeout=900)

    def secs(reply, field):
        return (reply.get(field) or 0) / 1e9

    eval_s = secs(second, "eval_duration")
    count = second.get("eval_count") or 0

    return {
        "tps": round(count / eval_s, 2) if eval_s and count else 0.0,
        "cold_load_s": round(secs(first, "load_duration") or max(wall - secs(first, "total_duration"), 0), 1),
        "first_token_s": round(secs(second, "load_duration") + secs(second, "prompt_eval_duration"), 2),
        "ctx": ctx,
        "when": int(time.time()),
    }


def unload(client, name: str) -> None:
    try:
        client.chat(name, [{"role": "user", "content": "."}], options={"num_predict": 1}, keep_alive="0", timeout=60)

    except Exception:
        pass


def benchmark(client, machine, names=None, keep_warm: str | None = None, out=print, runner=run_one, save=True) -> dict:
    """Time the installed chat models that fit this machine (skips ones far too big). Returns the saved data."""

    installed = client.models()
    cands = [c for c in installed_candidates(installed) if c.info.roles and "embed" not in c.info.roles]
    data = load_bench() if load_bench().get("machine") == _fingerprint(machine) else {}
    results = dict(data.get("models") or {})

    for c in cands:
        if names and not any(model_key(c.installed_name) == model_key(n) or c.installed_name == n for n in names):
            continue

        if fit(c.info, machine).mode in ("none",):
            out(f"  {c.installed_name}: too big for this machine, skipped")

            continue

        out(f"  {c.installed_name}: timing ...")

        try:
            r = runner(client, c.installed_name)

        except Exception as error:
            out(f"    failed: {error}")

            continue

        finally:
            if model_key(c.installed_name) != model_key(keep_warm or ""):
                unload(client, c.installed_name)

        results[model_key(c.installed_name)] = r
        out(f"    {r['tps']} words/s, first word {r['first_token_s']} s, cold load {r['cold_load_s']} s")

    result = {"machine": _fingerprint(machine), "models": results}

    if save:
        from riya.paths import riya_home, write_text_atomic

        write_text_atomic(riya_home() / "bench.json", json.dumps(result, indent=2))

    return result
