"""The router picks by hardware, with fake machines and fake installed models (CI has no GPU)."""

import json
import re
from pathlib import Path

import pytest

from riya.local import registry, router
from riya.local.hardware import Machine
from riya.local.profiles import PROFILES, effective_machine, forced_profile, get_profile, save_state

GB = {"qwen3.5:0.8b": 1.0, "qwen3.5:2b-q4_K_M": 1.9, "qwen3.5:4b-q4_K_M": 3.3, "qwen3.5:9b": 6.6, "qwen3.5:27b": 17.0,
      "qwen3:32b": 20.0, "llama3.3:70b": 43.0, "moondream:latest": 1.7, "nomic-embed-text:latest": 0.3}


def installed(*names):
    return [{"name": n, "size_gb": GB.get(n, 2.0)} for n in names]


EVERYTHING = installed(*GB)
LAPTOP_SET = installed("qwen3.5:2b-q4_K_M", "qwen3.5:4b-q4_K_M", "qwen3.5:9b", "moondream:latest", "nomic-embed-text:latest")


def pick(role, names, profile, env=None, bench=None):
    return router.choose(role, names, get_profile(profile), bench or {}, env or {})


def test_the_same_code_picks_a_small_model_on_the_laptop_and_a_big_one_on_a_big_box():
    assert pick("light", EVERYTHING, "this-laptop").name == "qwen3.5:2b-q4_K_M"
    assert pick("instant", EVERYTHING, "this-laptop").name == "qwen3.5:2b-q4_K_M"
    assert pick("heavy", EVERYTHING, "this-laptop").name == "qwen3.5:4b-q4_K_M"
    assert pick("heavy", EVERYTHING, "xlarge").name == "llama3.3:70b"
    assert pick("heavy", EVERYTHING, "large").name == "qwen3:32b"
    assert pick("heavy", EVERYTHING, "medium").name == "qwen3.5:9b"


def test_nothing_in_the_picks_is_a_fixed_name_the_same_installed_set_gives_different_answers():
    names = {pick("heavy", EVERYTHING, p).name for p in PROFILES}

    assert len(names) >= 4


def test_a_four_gb_pc_with_no_gpu_runs_from_memory_and_wants_the_smallest():
    p = pick("light", LAPTOP_SET, "low-ram-pc")

    assert p.mode == "tight" and p.num_gpu == 0 and p.num_ctx <= 2048
    assert p.pull == "qwen3.5:0.8b"  # a smaller one would suit it better
    assert pick("light", installed("qwen3.5:0.8b"), "low-ram-pc").mode == "cpu"


def test_when_nothing_installed_fits_it_names_what_to_pull_with_a_plain_message():
    p = pick("heavy", installed("llama3.3:70b"), "this-laptop")

    assert p.name is None and p.pull and "download" in p.note.lower()
    assert registry.find(p.pull).size_gb <= router.PULL_CAP_GB["small"]


def test_recommendations_respect_the_tier_size_cap():
    for name, machine in PROFILES.items():
        for role in ("light", "heavy", "vision", "code"):
            rec = router.recommend(role, machine)

            assert rec is not None
            assert rec.size_gb <= max(router.PULL_CAP_GB[router.tier_of(machine)], 1.8), (name, role, rec.name)


def test_tiers():
    assert [router.tier_of(PROFILES[n]) for n in ("low-ram-pc", "this-laptop", "medium", "large", "xlarge")] == \
        ["tiny", "small", "medium", "large", "xlarge"]


def test_vision_prefers_the_model_that_can_read_pictures():
    assert pick("vision", LAPTOP_SET, "this-laptop").name == "qwen3.5:4b-q4_K_M"
    assert pick("vision", installed("moondream:latest"), "this-laptop").name == "moondream:latest"


def test_embedding_model_stays_stable_and_off_the_card_on_small_machines():
    p = pick("embed", installed("mxbai-embed-large:latest", "nomic-embed-text:latest"), "this-laptop")

    assert p.name == "nomic-embed-text:latest" and p.num_gpu == 0


def test_unknown_custom_models_are_used_only_when_nothing_known_is_installed():
    assert pick("light", installed("acme-tuned:1b", "qwen3.5:2b-q4_K_M"), "this-laptop").name == "qwen3.5:2b-q4_K_M"
    assert pick("light", [{"name": "acme-tuned:1b", "size_gb": 0.7}], "this-laptop").name == "acme-tuned:1b"
    assert pick("light", [{"name": "tiny-thing-25m", "size_gb": 0.05}], "this-laptop").name == "tiny-thing-25m"


def test_measured_speed_beats_the_estimate_and_other_machines_numbers_are_ignored():
    laptop = get_profile("this-laptop")
    real = Machine("Linux", 8, 14.0, 4.0, "gpu")
    bench = {"machine": router._fingerprint(real), "models": {"qwen3.5:4b-q4_K_M": {"tps": 2.0}}}
    slow = router.choose("heavy", LAPTOP_SET, real, bench, {})

    assert slow.name != "qwen3.5:4b-q4_K_M"  # measured 2 words/s: the estimate no longer wins
    # profile machines never use measurements from the real one
    assert router.choose("heavy", LAPTOP_SET, laptop, bench, {}).name == "qwen3.5:4b-q4_K_M"


def test_forcing_nine_billion_on_the_laptop_is_allowed_with_a_plain_speed_note():
    for env in ({"RIYA_FORCE_MODEL": "9b"}, {"RIYA_FORCE_MODEL": "qwen3.5:9b"}):
        p = pick("heavy", LAPTOP_SET, "this-laptop", env)

        assert p.name == "qwen3.5:9b" and p.forced and "background" in p.note

    assert pick("light", LAPTOP_SET, "this-laptop", {"RIYA_FORCE_MODEL": "9b"}).name == "qwen3.5:2b-q4_K_M"  # snappy replies stay small


def test_forced_model_that_is_not_installed_says_how_to_get_it_and_keeps_answering():
    p = pick("heavy", installed("qwen3.5:2b-q4_K_M", "qwen3.5:4b-q4_K_M"), "this-laptop", {"RIYA_FORCE_MODEL": "9b"})

    assert p.pull == "qwen3.5:9b" and "ollama pull" in p.note and p.name == "qwen3.5:4b-q4_K_M" and not p.forced


def test_the_use_command_saves_the_force_and_auto_clears_it(tmp_path, capsys):
    from riya.cli_models import cmd_models

    assert cmd_models(["use", "9b"]) == 0
    assert router.forced_model("heavy", {}) == "qwen3.5:9b"
    assert router.forced_model("light", {}) is None
    assert cmd_models(["use", "auto"]) == 0
    assert router.forced_model("heavy", {}) is None


def test_config_heavy_model_forces_too():
    assert router.forced_model("heavy", {}, {"heavy_model": "9b"}) == "qwen3.5:9b"


def test_speech_model_size_follows_the_hardware():
    assert router.stt_model(get_profile("this-laptop")) == "small"
    assert router.stt_model(get_profile("low-ram-pc")) == "base"
    assert router.stt_model(get_profile("large")) in ("medium", "large-v3")
    assert router.stt_model(get_profile("this-laptop"), english_only=True) == "small.en"


def test_runtime_settings_scale_with_room():
    small = router.choose("heavy", EVERYTHING, get_profile("this-laptop"), {}, {})
    big = router.choose("heavy", EVERYTHING, get_profile("xlarge"), {}, {})

    assert big.num_ctx > small.num_ctx and big.keep_alive != "" and small.options()["num_ctx"] == small.num_ctx


# ---- profiles ----------------------------------------------------------------------------------

def test_profile_env_forces_the_machine(monkeypatch):
    monkeypatch.setenv("RIYA_HW_PROFILE", "low-ram-pc")
    m = effective_machine()

    assert m.profile == "low-ram-pc" and m.ram_gb == 4 and m.vram_gb == 0 and router.tier_of(m) == "tiny"


def test_profile_saved_by_the_command_and_env_wins(monkeypatch):
    from riya.cli_models import cmd_models

    monkeypatch.delenv("RIYA_HW_PROFILE")
    assert forced_profile() == ""
    assert cmd_models(["profile", "large"]) == 0 and forced_profile() == "large"
    monkeypatch.setenv("RIYA_HW_PROFILE", "small")
    assert forced_profile() == "small"
    monkeypatch.delenv("RIYA_HW_PROFILE")
    assert cmd_models(["profile", "off"]) == 0 and forced_profile() == ""
    assert cmd_models(["profile", "nonsense"]) == 2


def test_unknown_profile_never_breaks_the_daemon(monkeypatch):
    monkeypatch.setenv("RIYA_HW_PROFILE", "typo")

    assert effective_machine(detect=lambda: Machine("Linux", 4, 8.0, 0.0)).profile == ""


def test_pick_local_models_is_a_thin_wrapper_over_the_router():
    from riya.ai.providers import pick_local_models

    names = ["qwen3.5:4b-q4_K_M", "qwen3.5:2b-q4_K_M", "nomic-embed-text:latest", "moondream:latest"]

    assert pick_local_models(names, small=True)[0] == "qwen3.5:2b-q4_K_M"
    assert pick_local_models(names)[0] == "qwen3.5:4b-q4_K_M"
    assert pick_local_models(names, model="mine:1b")[0] == "mine:1b"


# ---- the list / recommend / benchmark commands ---------------------------------------------------

class FakeClient:
    def __init__(self, names):
        self._names, self.calls = names, []

    def running(self):
        return True

    def models(self):
        return installed(*self._names)

    def has(self, name):
        return name in self._names

    def chat(self, model, messages, **kw):
        self.calls.append((model, kw.get("keep_alive")))

        return {"eval_count": 40, "eval_duration": 2_000_000_000, "load_duration": 3_000_000_000,
                "prompt_eval_duration": 100_000_000, "total_duration": 5_000_000_000}


def test_list_shows_the_picks_and_the_forced_heavy(monkeypatch, tmp_path):
    from riya.cli_models import show_list

    monkeypatch.setenv("RIYA_FORCE_MODEL", "9b")
    lines = []
    show_list(FakeClient(["qwen3.5:2b-q4_K_M", "qwen3.5:4b-q4_K_M", "qwen3.5:9b", "nomic-embed-text:latest"]), get_profile("this-laptop"), lines.append)
    text = "\n".join(lines)

    assert re.search(r"light\s+qwen3.5:2b", text) and re.search(r"heavy\s+qwen3.5:9b.*chosen by hand", text) and "this-laptop" in text


def test_benchmark_saves_numbers_unloads_and_keeps_the_warm_one(tmp_path):
    from riya.local import bench

    client = FakeClient(["qwen3.5:2b-q4_K_M", "qwen3.5:4b-q4_K_M"])
    real = Machine("Linux", 8, 14.0, 4.0, "gpu")
    out = bench.benchmark(client, real, keep_warm="qwen3.5:2b-q4_K_M", out=lambda *a: None)
    saved = json.loads((Path(__import__("riya.paths", fromlist=["x"]).riya_home()) / "bench.json").read_text())

    assert saved["models"]["qwen3.5:4b"]["tps"] == 20.0 and out["machine"] == saved["machine"]
    assert ("qwen3.5:4b-q4_K_M", "0") in client.calls and ("qwen3.5:2b-q4_K_M", "0") not in client.calls


def test_benchmark_refuses_while_a_profile_is_forced(capsys):
    from riya.cli_models import cmd_benchmark

    assert cmd_benchmark([], get_profile("this-laptop"), FakeClient([])) == 1


# ---- nothing outside the registry names a model ---------------------------------------------------

def test_no_caller_hardcodes_a_model_name():
    root = Path(router.__file__).resolve().parents[1]
    allowed = {"registry.py"}
    pattern = re.compile(r"""["'](qwen[\w.]*|llama[\d.]*|gemma\d*|phi\d*|mistral|deepseek[\w.-]*):\d|["'](moondream|nomic-embed-text|mxbai-embed-large):""")
    hits = []

    for path in root.rglob("*.py"):
        if path.name in allowed or "__pycache__" in path.parts:
            continue

        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if pattern.search(line) and not line.lstrip().startswith(("#", '"""')):
                hits.append(f"{path.relative_to(root)}:{number}: {line.strip()[:80]}")

    assert not hits, "\n".join(hits)
