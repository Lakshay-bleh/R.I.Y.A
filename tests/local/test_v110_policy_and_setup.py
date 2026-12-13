import socket
import types

import pytest

from riya.local import policy
from riya.local.catalog import plan_for
from riya.local.hardware import Machine, detect_machine
from riya.local.ollama import OllamaClient, OllamaError, find_binary, install_command, start_server
from riya.local import setup as local_setup


@pytest.fixture(autouse=True)
def guard_off():
    yield
    policy.remove_guard()


# -- offline guard: prove nothing calls out ---------------------------------------


def test_offline_guard_blocks_every_non_local_connection():
    policy.install_guard()
    s = socket.socket()

    try:
        for target in (("93.184.216.34", 80), ("example.com", 443), ("8.8.8.8", 53)):
            with pytest.raises(policy.OfflineError, match="offline"):
                s.connect(target)

        with pytest.raises(policy.OfflineError):
            socket.create_connection(("example.org", 80), timeout=1)

        with pytest.raises(policy.OfflineError):
            socket.getaddrinfo("api.anthropic.com", 443)

        with pytest.raises(policy.OfflineError):
            s.connect_ex(("1.1.1.1", 80))
    finally:
        s.close()


def test_offline_guard_lets_localhost_through():
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    policy.install_guard()
    client = socket.create_connection(("127.0.0.1", server.getsockname()[1]), timeout=2)
    client.close()
    server.close()
    socket.getaddrinfo("localhost", 80)


def test_requests_to_the_internet_fail_while_offline():
    import requests

    policy.install_guard()

    with pytest.raises(Exception) as error:
        requests.get("http://example.com", timeout=2)

    assert "offline" in str(error.value).lower()


def test_allow_network_is_scoped_to_user_requested_tools():
    policy.install_guard()
    s = socket.socket()

    try:
        with policy.allow_network():
            # not blocked by the guard (it will fail to connect for real reasons, quickly)
            s.settimeout(0.01)
            try:
                s.connect(("192.0.2.1", 9))
            except policy.OfflineError:
                pytest.fail("guard should be lifted inside allow_network")
            except OSError:
                pass

        with pytest.raises(policy.OfflineError):
            s.connect(("192.0.2.1", 9))
    finally:
        s.close()


def test_guard_is_idempotent_and_removable():
    real = socket.socket.connect
    policy.install_guard()
    policy.install_guard()
    assert policy.guard_active()
    policy.remove_guard()
    assert socket.socket.connect is real and not policy.guard_active()


def test_offline_and_cloud_switches(monkeypatch):
    assert not policy.is_offline() and not policy.cloud_enabled()
    monkeypatch.setenv("RIYA_CLOUD", "1")
    assert policy.cloud_enabled()
    monkeypatch.setenv("RIYA_OFFLINE", "yes")
    assert policy.is_offline() and not policy.cloud_enabled() and not policy.cloud_enabled(True)
    assert policy.enforce() and policy.guard_active()


def test_cloud_switch_from_config(monkeypatch):
    from riya.core import config as core

    monkeypatch.setitem(core.config, "ai.cloud", "on")

    assert policy.cloud_enabled()
    assert not policy.cloud_enabled(False)


def test_cloud_backends_are_never_built_when_offline(monkeypatch):
    from riya.ai.providers import NoBackendError, resolve_backend

    env = {"RIYA_OFFLINE": "1", "ANTHROPIC_API_KEY": "k", "RIYA_CLOUD": "1"}
    choice = resolve_backend(env=env, config={}, probe=lambda s=None: ["m"], brain_factory=lambda m: m)

    assert choice.provider == "ollama"
    with pytest.raises(NoBackendError):
        resolve_backend(env={**env, "RIYA_AI_PROVIDER": "anthropic"}, config={}, probe=lambda s=None: None)


# -- hardware and the model plan -------------------------------------------------------


def machine(ram=14, vram=0, system="Linux", apple=False):
    return Machine(system, 8, ram, vram, "gpu" if vram else "", apple)


@pytest.mark.parametrize("m,tier,chat,planner,vision", [
    (machine(4), "low", "qwen3.5:0.8b", None, "qwen3.5:0.8b"),
    (machine(14, 4), "mid", "qwen3.5:2b-q4_K_M", "qwen3.5:4b-q4_K_M", "qwen3.5:4b-q4_K_M"),
    (machine(16), "mid", "qwen3.5:0.8b", "qwen3.5:4b-q4_K_M", "qwen3.5:0.8b"),
    (machine(32, 12), "high", "qwen3.5:9b", None, "llama3.2-vision:11b"),
    (machine(16, 0, "Darwin", True), "high", "qwen3.5:4b-q4_K_M", "qwen3.5:9b", "llama3.2-vision:11b"),
])
def test_plan_matches_hardware(m, tier, chat, planner, vision):
    plan = plan_for(m)

    assert m.tier == tier and plan.chat.ollama == chat
    assert (plan.planner.ollama if plan.planner else None) == planner
    assert plan.vision.ollama == vision and plan.embed.ollama == "nomic-embed-text:latest"


def test_vision_model_stays_under_two_gigabytes():
    assert plan_for(machine()).vision.size_gb < 2  # a CPU-only 14 GB machine gets the tiny picture model


def test_detect_machine_with_injected_probes():
    m = detect_machine(system="Windows", ram_bytes=16 * 1024 ** 3, cpus=12, nvidia=lambda: (6.0, "RTX"), machine="AMD64")

    assert (m.os, m.ram_gb, m.vram_gb, m.cpu_count) == ("Windows", 16, 6.0, 12) and m.tier == "mid"
    assert "RTX" in m.describe()


# -- ollama client -------------------------------------------------------------------------


class Resp:
    def __init__(self, payload=None, status=200, lines=()):
        self.payload, self.status_code, self.text, self._lines = payload, status, str(payload), lines

    def json(self):
        return self.payload

    def iter_lines(self):
        return iter(self._lines)


class Http:
    def __init__(self, tags=None, post=None, down=False):
        self.tags = None if down else (tags if tags is not None else {"models": []})
        self.post_resp = post
        self.posts = []

    def get(self, url, timeout=None):
        if self.tags is None:
            raise ConnectionError("down")

        return Resp(self.tags)

    def post(self, url, json=None, timeout=None, stream=False):
        self.posts.append((url, json))

        return self.post_resp or Resp({"message": {"content": "hi"}, "embeddings": [[1.0]]})


def test_client_lists_models_and_detects_server():
    client = OllamaClient("http://x", Http({"models": [{"name": "a:latest", "size": 2 * 1024 ** 3}]}))

    assert client.running() and client.has("a") and not client.has("b")
    assert client.models() == [{"name": "a:latest", "size_gb": 2.0}]
    assert not OllamaClient("http://x", Http(down=True)).running()
    assert OllamaClient("http://x", Http(down=True)).models() == []


def test_client_chat_sends_format_images_and_no_thinking():
    http = Http()
    OllamaClient("http://x", http).chat("m", [{"role": "user", "content": "q"}], fmt={"type": "object"}, images=["b64"])

    url, body = http.posts[0]
    assert url == "http://x/api/chat" and body["format"] == {"type": "object"} and body["think"] is False
    assert body["messages"][-1]["images"] == ["b64"] and body["stream"] is False


def test_client_errors_are_wrapped():
    with pytest.raises(OllamaError, match="500"):
        OllamaClient("http://x", Http(post=Resp("boom", 500))).chat("m", [])


def test_pull_streams_progress_and_reports_errors():
    import json

    lines = [json.dumps({"status": "pulling", "completed": 50, "total": 100}).encode(),
             json.dumps({"status": "success"}).encode()]
    seen = []
    OllamaClient("http://x", Http(post=Resp(lines=lines))).pull("m", lambda *a: seen.append(a))

    assert seen == [("pulling", 50, 100), ("success", 0, 0)]
    with pytest.raises(OllamaError, match="no such"):
        OllamaClient("http://x", Http(post=Resp(lines=[json.dumps({"error": "no such model"}).encode()]))).pull("m")


def test_install_commands_per_os():
    have = lambda name: "/bin/" + name

    assert install_command(machine(system="Windows"), have)[:3] == ["winget", "install", "-e"]
    assert install_command(machine(system="Darwin"), have) == ["brew", "install", "ollama"]
    assert "ollama.com/install.sh" in install_command(machine(), have)[-1]
    assert install_command(machine(system="Windows"), lambda n: None) is None


def test_find_binary_checks_known_locations():
    assert find_binary(which=lambda n: "/usr/bin/ollama") == "/usr/bin/ollama"
    assert find_binary(which=lambda n: None, exists=lambda p: p == "/usr/local/bin/ollama", system="Linux") == "/usr/local/bin/ollama"
    assert find_binary(which=lambda n: None, exists=lambda p: False, system="Linux") is None


def test_start_server_launches_and_waits():
    state = {"up": False}

    class Client:
        def running(self):
            return state["up"]

    launched = []
    assert start_server("/bin/ollama", Client(), 2, popen=lambda cmd, **k: (launched.append(cmd), state.update(up=True))) is True
    assert launched == [["/bin/ollama", "serve"]]


# -- setup flow --------------------------------------------------------------------------------


class FakeClient:
    def __init__(self, running=True, installed=()):
        self._running, self.installed, self.pulled = running, list(installed), []

    def running(self):
        return self._running

    def models(self):
        return [{"name": n, "size_gb": 1.0} for n in self.installed]

    def pull(self, name, progress=None):
        self.pulled.append(name)
        progress and progress("pulling", 1, 2)


def run_setup(client, answers=("y",), **kw):
    lines = []
    iterator = iter(answers)
    code = local_setup.setup_local(machine=kw.pop("m", machine(14, 4)), client=client, input_fn=lambda p: next(iterator),
                                   out=lines.append, **kw)

    return code, "\n".join(lines)


def test_setup_shows_sizes_asks_then_pulls_only_missing_models():
    client = FakeClient(installed=["qwen3.5:4b-q4_K_M", "nomic-embed-text:latest"])
    code, out = run_setup(client)

    assert code == 0 and client.pulled == ["qwen3.5:2b-q4_K_M"]
    assert "~1.9 GB" in out and "Download total" in out


def test_setup_declined_downloads_nothing():
    client = FakeClient()
    code, _ = run_setup(client, answers=("n",))

    assert code == 1 and client.pulled == []


def test_setup_plan_only_never_downloads():
    client = FakeClient()
    code, out = run_setup(client, plan_only=True)

    assert code == 0 and client.pulled == [] and "to download" in out


def test_setup_already_complete():
    client = FakeClient(installed=["qwen3.5:2b-q4_K_M", "qwen3.5:4b-q4_K_M", "nomic-embed-text:latest"])
    code, out = run_setup(client)

    assert code == 0 and "already installed" in out


def test_setup_installs_ollama_after_confirmation(monkeypatch):
    client = FakeClient(running=False)
    ran = []
    monkeypatch.setattr(local_setup, "find_binary", lambda which=None: "/bin/ollama" if ran else None)
    monkeypatch.setattr(local_setup, "start_server", lambda binary, c: setattr(c, "_running", True) or True)
    code, out = run_setup(client, answers=("y", "y"), runner=lambda cmd: ran.append(cmd) or types.SimpleNamespace(returncode=0),
                          which=lambda n: "/bin/" + n)

    assert ran and ran[0][0] == "sh" and "Install Ollama" not in out and code == 0
    assert set(client.pulled) == {"qwen3.5:2b-q4_K_M", "qwen3.5:4b-q4_K_M", "nomic-embed-text:latest"}


def test_setup_refuses_to_install_ollama_without_a_yes(monkeypatch):
    ran = []
    monkeypatch.setattr(local_setup, "find_binary", lambda which=None: None)
    code, _ = run_setup(FakeClient(running=False), answers=("n",), runner=lambda c: ran.append(c), which=lambda n: "/bin/" + n)

    assert code == 1 and ran == []


def test_setup_is_blocked_while_offline(monkeypatch):
    monkeypatch.setenv("RIYA_OFFLINE", "1")
    client = FakeClient()
    code, out = run_setup(client)

    assert code == 1 and "offline" in out and client.pulled == []


def test_gguf_fallback_downloads_with_huggingface_and_registers(monkeypatch, tmp_path):
    f = tmp_path / "qwen.gguf"
    f.write_bytes(b"x")
    calls = {}
    stored = {}
    storage = types.SimpleNamespace(store_from_path=lambda path, name: stored.update(path=path, name=name) or types.SimpleNamespace(name=name))
    monkeypatch.setattr("riya.ai.api.get_storage", lambda: storage)
    lines = []

    code = local_setup.setup_gguf(machine(14, 4), out=lines.append, assume_yes=True,
                                  download=lambda repo_id, filename: calls.update(repo=repo_id, file=filename) or str(f))

    assert code == 0 and calls["repo"].startswith("Qwen/") and stored["name"] == "qwen2.5-1.5b-instruct-q4_k_m"


def test_first_run_offers_setup_only_without_a_model(monkeypatch):
    called = []
    monkeypatch.setattr(local_setup, "setup_local", lambda **k: called.append(1) or 0)
    monkeypatch.setattr(local_setup, "has_any_model", lambda client=None: False)

    assert local_setup.maybe_first_run(input_fn=lambda p: "y", out=lambda *a: None, is_tty=True) is True
    assert called == [1]
    assert local_setup.maybe_first_run(input_fn=lambda p: "n", out=lambda *a: None, is_tty=True) is False
    assert local_setup.maybe_first_run(input_fn=lambda p: "y", out=lambda *a: None, is_tty=False) is False
    monkeypatch.setattr(local_setup, "has_any_model", lambda client=None: True)
    assert local_setup.maybe_first_run(is_tty=True) is True


def test_models_report_lists_installed_and_missing():
    lines = []
    local_setup.models_report(FakeClient(installed=["qwen3.5:4b-q4_K_M"]), machine(14, 4), lines.append)
    text = "\n".join(lines)

    assert "qwen3.5:4b-q4_K_M" in text and "missing (riya setup local)" in text and "Offline mode: off" in text
