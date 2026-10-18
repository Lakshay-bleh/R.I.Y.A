import pytest

from riya.jarvis import models as M
from riya.jarvis.models import (
    Budget, LocalModel, choose_roles, discover_ollama, discover_openai, infer,
    parse_params, recommend, scan_gguf, score_chat,
)
from tests.jarvis.fake_servers import FakeOllama, FakeOpenAI

CPU = Budget(ram_mb=15000, cores=4)
CPU_BIG = Budget(ram_mb=64000, cores=16)
GPU = Budget(ram_mb=32000, vram_mb=24000, gpu=True, cores=8)
TINY = Budget(ram_mb=4000, cores=2)


def model(name, size_mb=None, kind="ollama", **over):
    g = infer(name)
    fields = dict(params_b=g["params_b"], active_b=g["active_b"], tools=g["tools"],
                  vision=g["vision"], embedding=g["embedding"], size_mb=size_mb)
    fields.update(over)

    return LocalModel(name, kind, "x", **fields)


LIBRARY = [
    model("qwen3:8b", 5200), model("qwen3:14b", 9300), model("qwen3:32b", 20000),
    model("qwen3:30b-a3b", 18500), model("llama3.2:3b", 2000), model("qwen2.5vl:7b", 6000),
    model("gemma3:4b", 3300), model("nomic-embed-text", 270), model("llama3.1:70b", 40000),
    model("qwen2.5-coder:7b", 4700), model("llava:7b", 4700), model("qwen3:1.7b", 1400),
    model("llama3:8b-base", 4700),
]


# ---- heuristics ----

@pytest.mark.parametrize("text,expected", [
    ("7.6B", 7.6), ("qwen3-8b-instruct", 8.0), ("334M", 0.334), ("llama3.2:3b", 3.0),
    ("Qwen2.5-Coder-14B-Instruct-Q4_K_M", 14.0), ("mistral", None), ("gemma3:27b", 27.0),
])
def test_parse_params(text, expected):
    assert parse_params(text) == expected


def test_infer_abilities_from_names():
    assert infer("qwen3:8b")["tools"] and not infer("llava:7b")["tools"]
    assert infer("qwen2.5vl:7b")["vision"] and infer("llama3.2-vision:11b")["vision"]
    assert infer("nomic-embed-text")["embedding"] and infer("bge-m3")["embedding"]
    assert not infer("qwen3:8b")["embedding"]
    assert infer("qwen3:30b-a3b")["active_b"] == 3.0


# ---- ranking ----

def roles(models, budget, **settings):
    from types import SimpleNamespace as NS

    return choose_roles(models, budget, NS(model="auto", vision_model="auto", fast_model="auto", **settings))


def test_cpu_laptop_gets_a_model_that_is_actually_usable():
    r = roles(LIBRARY, CPU)

    assert r.brain.id == "qwen3:8b"  # 14B+ would crawl, 32B does not even fit
    assert r.fast.id in ("qwen3:1.7b", "llama3.2:3b")
    assert r.embed.id == "nomic-embed-text"


def test_big_gpu_gets_the_biggest_model_that_fits():
    r = roles(LIBRARY, GPU)

    assert r.brain.id in ("qwen3:30b-a3b", "qwen3:32b")
    assert r.vision.id == "qwen2.5vl:7b"
    assert M.need_mb(r.fast) <= 6000  # the background model stays small


def test_a_70b_is_never_chosen_on_a_laptop():
    assert roles(LIBRARY, GPU).brain.id != "llama3.1:70b"
    assert roles(LIBRARY, CPU).brain.id != "llama3.1:70b"
    assert roles([model("llama3.1:70b", 40000)], CPU).notes  # warns when it is all there is


def test_tiny_machine_gets_the_smallest_model():
    assert roles(LIBRARY, TINY).brain.id in ("qwen3:1.7b", "llama3.2:3b")


def test_base_and_coder_models_lose_to_instruct_models():
    r = roles([model("qwen2.5-coder:7b", 4700), model("llama3:8b-base", 4700), model("qwen2.5:7b", 4700)], CPU)

    assert r.brain.id == "qwen2.5:7b"


def test_embedding_models_are_never_the_brain():
    assert score_chat(model("nomic-embed-text", 270), CPU) < -1e8
    assert roles([model("nomic-embed-text", 270)], CPU).brain is None


def test_vision_capable_brain_is_reused_for_screens():
    r = roles([model("qwen3-vl:8b", 6000), model("qwen2.5vl:7b", 6000)], CPU)

    assert r.brain.vision and r.vision is r.brain


def test_text_only_brain_gets_a_separate_vision_model():
    r = roles([model("qwen3:8b", 5200), model("qwen2.5vl:7b", 6000)], CPU)

    assert r.brain.id == "qwen3:8b" and r.vision.id == "qwen2.5vl:7b"


def test_tool_capable_beats_unknown_and_incapable():
    capable = model("qwen3:8b", 5200)
    unknown = model("some-model:8b", 5200)
    no_tools = model("some-model:8b", 5200, tools=False)

    assert score_chat(capable, CPU) > score_chat(unknown, CPU) > score_chat(no_tools, CPU)


def test_explicit_choices_win_and_missing_ones_are_reported():
    r = roles(LIBRARY, CPU, )
    from types import SimpleNamespace as NS

    r = choose_roles(LIBRARY, CPU, NS(model="llama3.2:3b", vision_model="auto", fast_model="nope"))

    assert r.brain.id == "llama3.2:3b" and any("nope" in n for n in r.notes)


def test_apple_silicon_and_gpu_budgets(monkeypatch):
    import platform

    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    monkeypatch.setattr(platform, "machine", lambda: "arm64")
    monkeypatch.setattr("riya.ai.hardware.detect_gpus", lambda: [])

    budget = M.hardware_budget()

    assert budget.gpu and budget.vram_mb == pytest.approx(budget.ram_mb * 0.7)


def test_recommendations_scale_with_memory():
    brain = lambda b: recommend(b)[0][1]

    assert brain(GPU) == "qwen3:14b" or brain(GPU) == "qwen3:32b"
    assert brain(CPU) == "qwen3:8b" and brain(TINY) == "qwen3:1.7b"
    assert brain(Budget(ram_mb=128000, cores=32)) == "qwen3:32b"
    assert any(r == "embed" for r, *_ in recommend(CPU))


# ---- discovery ----

def test_ollama_discovery_uses_reported_capabilities():
    server = FakeOllama([
        {"name": "qwen3:8b", "size": 5.2e9, "params": "8.2B", "quant": "Q4_K_M"},
        {"name": "mystery:latest", "size": 2e9, "params": "3.2B"},
        {"name": "bge-m3:latest", "size": 1e9, "params": "567M"},
    ])
    server.show = {
        "qwen3:8b": {"capabilities": ["completion", "tools", "thinking"],
                     "model_info": {"qwen3.context_length": 40960}},
        "mystery:latest": {"capabilities": ["completion", "vision"]},
        "bge-m3:latest": {"capabilities": ["embedding"]},
    }

    try:
        found = {m.id: m for m in discover_ollama(server.url)}
    finally:
        server.close()

    assert found["qwen3:8b"].tools and found["qwen3:8b"].thinking and found["qwen3:8b"].context == 40960
    assert found["qwen3:8b"].params_b == 8.2 and found["qwen3:8b"].quant == "Q4_K_M"
    assert found["qwen3:8b"].size_mb == pytest.approx(5200)
    # Authoritative capabilities override the name guess.
    assert found["mystery:latest"].vision and found["mystery:latest"].tools is False
    assert found["bge-m3:latest"].embedding


def test_ollama_discovery_survives_old_servers_without_show():
    server = FakeOllama([{"name": "qwen2.5:7b", "size": 4.7e9, "params": "7.6B"}])  # /api/show -> 404

    try:
        found = discover_ollama(server.url)
    finally:
        server.close()

    assert found[0].tools is True  # fell back to the name heuristic


def test_lm_studio_listing_separates_vision_chat_and_embedding_models():
    server = FakeOpenAI(lmstudio=True)

    try:
        found = {m.id: m for m in discover_openai(server.url)}
    finally:
        server.close()

    assert found["qwen2.5-vl-7b-instruct"].vision
    assert found["text-embedding-nomic-embed-text-v1.5"].embedding
    assert found["qwen3-8b"].context == 40960 and found["qwen3-8b"].tools


def test_plain_openai_server_listing():
    server = FakeOpenAI(models=["/models/Qwen2.5-7B-Instruct-Q4_K_M.gguf"])

    try:
        found = discover_openai(server.url)
    finally:
        server.close()

    assert found[0].kind == "openai" and found[0].params_b == 7.0 and found[0].tools


def test_discover_probes_everything_and_ignores_dead_ports(tmp_path, monkeypatch):
    ollama = FakeOllama([{"name": "qwen3:8b", "size": 5.2e9, "params": "8B"}])
    openai = FakeOpenAI(models=["local-model"])
    gguf = tmp_path / "Llama-3.2-3B-Instruct-Q4_K_M.gguf"
    gguf.write_bytes(b"x" * 2000)

    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setattr(M, "OLLAMA_DEFAULT", ollama.url)
    monkeypatch.setattr(M, "OPENAI_DEFAULTS", [openai.url, "http://127.0.0.1:9"])
    monkeypatch.setattr(M, "default_model_dirs", lambda: [])
    from types import SimpleNamespace as NS

    try:
        found = M.discover(NS(servers=[], model_dirs=[str(tmp_path)]))
    finally:
        ollama.close(); openai.close()

    assert {(m.kind, m.id) for m in found} == {
        ("ollama", "qwen3:8b"), ("openai", "local-model"), ("gguf", "Llama-3.2-3B-Instruct-Q4_K_M")}


def test_a_gguf_already_served_is_not_listed_twice(tmp_path, monkeypatch):
    ollama = FakeOllama([{"name": "qwen3:8b", "size": 5.2e9, "params": "8B"}])
    (tmp_path / "qwen3-8b.gguf").write_bytes(b"x")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setattr(M, "OLLAMA_DEFAULT", ollama.url)
    monkeypatch.setattr(M, "OPENAI_DEFAULTS", [])
    monkeypatch.setattr(M, "default_model_dirs", lambda: [])
    from types import SimpleNamespace as NS

    try:
        found = M.discover(NS(servers=[], model_dirs=[str(tmp_path)]))
    finally:
        ollama.close()

    assert [m.kind for m in found] == ["ollama"]


def test_gguf_scan_skips_adapters_and_extra_shards(tmp_path):
    (tmp_path / "Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf").write_bytes(b"x" * 100)
    (tmp_path / "mmproj-Qwen2.5-VL-7B-f16.gguf").write_bytes(b"x")
    (tmp_path / "big-70B-Q4-00001-of-00002.gguf").write_bytes(b"x")
    (tmp_path / "big-70B-Q4-00002-of-00002.gguf").write_bytes(b"x")
    (tmp_path / "notes.txt").write_text("hi")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "nomic-embed-text-v1.5.Q8_0.gguf").write_bytes(b"x")

    found = {m.id: m for m in scan_gguf([tmp_path, tmp_path / "missing"])}

    assert set(found) == {"Qwen2.5-VL-7B-Instruct-Q4_K_M", "big-70B-Q4-00001-of-00002",
                          "nomic-embed-text-v1.5.Q8_0"}
    assert found["Qwen2.5-VL-7B-Instruct-Q4_K_M"].vision and found["Qwen2.5-VL-7B-Instruct-Q4_K_M"].quant == "Q4_K_M"
    assert found["nomic-embed-text-v1.5.Q8_0"].embedding


def test_ollama_host_env(monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST", "0.0.0.0:11500")

    assert M._ollama_host() == "http://127.0.0.1:11500"

    monkeypatch.delenv("OLLAMA_HOST")

    assert M._ollama_host() == M.OLLAMA_DEFAULT
