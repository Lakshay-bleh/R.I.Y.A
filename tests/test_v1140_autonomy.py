"""1.14: hands-free mode. Reversible actions run without a prompt after an intent check; irreversible ones need a spoken approve."""

import threading
import time

import pytest

from riya.agent.audit import AuditLog
from riya.agent.loop import AgentLoop
from riya.autonomy import Gate, IntentVerifier, Verdict, classify, word_rule
from riya.ai.toolturn import ToolCall, ToolTurn
from riya.ai.tool_service import ToolService
from riya.tools.api import ToolAPI
from riya.tools.definition import Tool
from riya.tools.registry import ToolRegistry
from riya.tools.safety import SafetyPolicy
from riya.wake import config


def tool(name, risk="dangerous"):
    return Tool(name=name, description=f"test tool {name}", handler=lambda **k: "ok", metadata={"risk": risk, "category": "test"})


def test_what_is_reversible_and_what_is_not():
    assert classify(tool("web.search", "safe"), {"query": "x"}) == "safe"
    assert classify(tool("os.volume_set", "moderate"), {"level": 30}) == "reversible"
    assert classify(tool("app.open"), {"name": "chrome"}) == "reversible"
    assert classify(tool("files.delete"), {"path": "/tmp/x"}) == "reversible"  # trash with undo
    for name in ("filesystem.delete", "os.power", "system.disk_format", "system.pkg_remove", "mail.send", "phone.call", "ssh.run",
                 "os.run", "system.power_action", "logins.get", "some.new_dangerous_tool"):
        assert classify(tool(name), {}) == "catastrophic", name
    assert classify(tool("phone.send_text", "moderate"), {"to": "mum"}) == "catastrophic"
    assert classify(tool("os.type_text"), {"text": "git push --force origin main"}) == "catastrophic"
    assert classify(tool("os.type_text"), {"text": "hello"}) == "reversible"
    assert classify(tool("app.open"), {"name": "rm -rf /tmp/x"}) == "catastrophic"


def test_the_word_rule_never_lets_a_destructive_tool_run_for_a_harmless_request():
    assert word_rule("open YouTube", "files.delete")
    assert word_rule("delete the old report", "files.delete") is None
    assert word_rule("open YouTube", "app.open") is None


class FakeClient:
    def __init__(self, answers, installed=("qwen3.5:2b-q4_K_M", "qwen3.5:4b-q4_K_M")):
        self.answers, self.installed, self.asked = dict(answers), installed, []

    def models(self):
        return [{"name": n} for n in self.installed]

    def chat(self, model, messages, fmt=None, options=None, keep_alive=""):
        self.asked.append(model)
        match = self.answers[model.split("-")[0]]

        return {"message": {"content": '{"match": %s, "means": "opens a page"}' % ("true" if match else "false")}}


def test_both_small_models_must_agree():
    client = FakeClient({"qwen3.5:2b": True, "qwen3.5:4b": True})
    assert IntentVerifier(client).check("open youtube", "app.open", {"name": "youtube"}).ok
    assert client.asked == ["qwen3.5:2b-q4_K_M", "qwen3.5:4b-q4_K_M"]

    client = FakeClient({"qwen3.5:2b": True, "qwen3.5:4b": False})
    assert not IntentVerifier(client).check("open youtube", "app.open", {"name": "youtube"}).ok

    client = FakeClient({"qwen3.5:2b": False, "qwen3.5:4b": True})
    assert not IntentVerifier(client).check("open youtube", "app.open", {"name": "youtube"}).ok
    assert client.asked == ["qwen3.5:2b-q4_K_M"]  # no need to wake the bigger one


def test_a_missing_model_or_a_crash_is_a_no_not_a_yes():
    assert not IntentVerifier(FakeClient({}, installed=("qwen3.5:2b-q4_K_M",))).check("open youtube", "app.open", {}).ok

    class Broken(FakeClient):
        def chat(self, *a, **k):
            raise ConnectionError("down")

    assert not IntentVerifier(Broken({})).check("open youtube", "app.open", {}).ok


class Verifier:
    def __init__(self, ok):
        self.ok, self.calls = ok, []

    def check(self, said, name, arguments):
        self.calls.append((said, name))

        return Verdict(self.ok, "opens a page", "" if self.ok else "does not match")


def gate(mode, ok=True, answers=()):
    asked, verifier, logged = [], Verifier(ok), []
    replies = list(answers)

    def ask(prompt, timeout):
        asked.append(prompt)

        return replies.pop(0) if replies else False

    return Gate("open youtube", ask, verifier, load=lambda: mode, log=lambda **f: logged.append(f)), asked, verifier, logged


def test_ask_mode_is_unchanged():
    g, asked, verifier, _ = gate("ask")

    assert g(tool("app.open"), {"name": "chrome"}) is None and not asked and not verifier.calls


def test_auto_runs_a_reversible_action_with_no_prompt_after_the_check():
    g, asked, verifier, logged = gate("auto", ok=True)

    assert g(tool("app.open"), {"name": "youtube"}) is True
    assert not asked and verifier.calls and logged[0]["verified"] is True


def test_a_mismatch_is_not_run_and_falls_back_to_a_spoken_question():
    g, asked, _, _ = gate("auto", ok=False, answers=[False])

    assert g(tool("files.delete"), {"path": "/home/x/report.txt"}) is False
    assert asked and asked[0].startswith("I think you want me to") and asked[0].endswith("Say yes or no.")

    g, asked, _, _ = gate("auto", ok=False, answers=[True])
    assert g(tool("app.open"), {"name": "youtube"}) is True


def test_a_catastrophic_action_always_waits_for_a_spoken_approve_and_no_answer_means_no():
    g, asked, verifier, _ = gate("auto", ok=True, answers=[])

    assert g(tool("os.power"), {"action": "shutdown"}) is False  # nobody answered
    assert asked[0].startswith("About to ") and "Say approve" in asked[0] and not verifier.calls

    g, asked, _, _ = gate("auto", answers=[True])
    assert g(tool("filesystem.delete"), {"path": "/home/x/a"}) is True


def make_service(handlers):
    registry = ToolRegistry()

    for name, (risk, handler) in handlers.items():
        registry.register(Tool(name=name, description=f"test tool {name}", handler=handler, metadata={"risk": risk, "category": "test"}))

    return ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy()))


class Script:
    supports_tools = True

    def __init__(self, *turns):
        self.turns = list(turns)

    def chat_with_tools(self, messages, tools, config=None):
        return self.turns.pop(0)


def test_the_loop_runs_a_gated_action_without_confirm_and_skips_a_refused_one(tmp_path):
    ran = []
    service = make_service({"app.open": ("dangerous", lambda **k: ran.append("open") or "opened"),
                            "files.delete": ("dangerous", lambda **k: ran.append("delete") or "deleted")})
    turns = [ToolTurn(tool_calls=[ToolCall("1", "app.open", {"name": "youtube"})]),
             ToolTurn(tool_calls=[ToolCall("2", "files.delete", {"path": "/x"})]), ToolTurn(text="done")]
    confirmed = []

    def the_gate(t, arguments):
        return t.name == "app.open"  # allowed; the delete does not match what was asked

    loop = AgentLoop(Script(*turns), service, confirm=lambda t, a: confirmed.append(t.name) or False, max_steps=5,
                     on_event=lambda *a, **k: None, audit=AuditLog(tmp_path / "a.jsonl"), gate=the_gate)
    result = loop.run("open youtube")

    assert ran == ["open"] and confirmed == []
    assert [s.ok for s in result.steps] == [True, False]


def test_config_accepts_only_ask_or_auto(tmp_path, monkeypatch):
    monkeypatch.setenv("RIYA_HOME", str(tmp_path))

    assert config.load()["autonomy"] == "ask"
    assert config.save(autonomy="auto")["autonomy"] == "auto"

    with pytest.raises(ValueError):
        config.save(autonomy="yolo")


def test_the_spoken_switches():
    from riya.wake.assistant import Assistant

    for said in ("work on your own", "Riya, stop asking me to approve every command", "be autonomous please"):
        assert Assistant.AUTO_WORDS.search(said), said

    for said in ("ask me first", "check with me before you do things", "stop working on your own"):
        assert Assistant.ASK_WORDS.search(said) and not Assistant.AUTO_WORDS.search(said), said

    assert not Assistant.AUTO_WORDS.search("open youtube") and not Assistant.ASK_WORDS.search("what is the weather")
