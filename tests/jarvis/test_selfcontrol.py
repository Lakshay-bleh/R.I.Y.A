import pytest

from riya.jarvis import selfcontrol
from riya.jarvis.assistant import Jarvis
from riya.jarvis.brain import ScriptedBrain, Stack, Step, ToolCall
from riya.jarvis.models import LocalModel
from riya.jarvis.selfcontrol import SELF_SETTABLE, USER_ONLY, SelfControl, skills_dir
from riya.jarvis.settings import JarvisSettings, load_settings


class Quiet:
    def available(self):
        return False

    def speak(self, text):
        pass


def make(steps=(), **settings):
    spoken = []
    jarvis = Jarvis(JarvisSettings(**settings), brain=ScriptedBrain(list(steps)), speaker=Quiet(), out=spoken.append)

    return jarvis, SelfControl(jarvis), spoken


def install(monkeypatch, models):
    monkeypatch.setattr("riya.jarvis.models.discover", lambda settings=None: models)


MODELS = [
    LocalModel("qwen3:8b", "ollama", "x", params_b=8, size_mb=5200, tools=True),
    LocalModel("qwen3:14b", "ollama", "x", params_b=14, size_mb=9300, tools=True),
    LocalModel("qwen2.5vl:7b", "ollama", "x", params_b=7, size_mb=6000, vision=True, tools=False),
    LocalModel("nomic-embed-text", "ollama", "x", params_b=0.137, size_mb=270, embedding=True),
]


# ---- the registry of what it may and may not change ----

def test_permission_settings_are_user_only_and_never_overlap_with_settable():
    assert not (set(USER_ONLY) & SELF_SETTABLE)

    for key in ("autonomy", "ha_token", "ha_url", "servers", "model_dirs", "tts_command", "browser", "piper_voice"):
        assert key in USER_ONLY


def test_the_assistant_cannot_widen_its_own_permissions():
    jarvis, control, _ = make()

    for key in USER_ONLY:
        with pytest.raises(PermissionError, match="only be changed by you"):
            control.set_setting(key, "autonomous")

    assert load_settings().autonomy == "supervised"
    assert jarvis.settings.autonomy == "supervised"


def test_unknown_settings_are_rejected_with_the_allowed_list():
    _, control, _ = make()

    with pytest.raises(ValueError, match="Changeable"):
        control.set_setting("nonsense", "1")


def test_settable_settings_are_saved_validated_and_applied():
    jarvis, control, _ = make(max_steps=25)

    assert control.set_setting("max_steps", "7") == {"max_steps": 7}
    assert load_settings().max_steps == 7 and jarvis.settings.max_steps == 7

    with pytest.raises(ValueError):
        control.set_setting("tool_mode", "magic")

    agent = jarvis.new_agent()
    control.set_setting("max_steps", "9")

    assert agent.max_steps == 9  # running agents pick it up


def test_status_shows_models_settings_and_what_it_cannot_change():
    jarvis, control, _ = make(user_name="Lakshay")
    status = control.status()

    assert status["brain"] == "scripted" and status["tools"] > 100
    assert status["settings"]["user_name"] == "Lakshay" and status["settings"]["autonomy"] == "supervised"
    assert "ha_token" not in status["settings"] and "ha_token" in status["cannot_change_myself"]


# ---- switching models ----

def test_models_lists_runtime_and_role(monkeypatch):
    _, control, _ = make()
    install(monkeypatch, MODELS)
    rows = {m["model"]: m for m in control.models()}

    assert rows["qwen3:8b"]["role"] and rows["nomic-embed-text"]["role"] == "memory"
    assert rows["qwen2.5vl:7b"]["vision"] and rows["qwen3:8b"]["runtime"] == "ollama"


def test_set_model_saves_the_choice_and_rebuilds_the_running_stack(monkeypatch):
    jarvis, control, _ = make()
    install(monkeypatch, MODELS)
    rebuilt = []
    monkeypatch.setattr(Jarvis, "reload_models", lambda self: rebuilt.append(self.settings.model))

    assert control.set_model("brain", "14b") == {"role": "brain", "now": "qwen3:14b"}
    assert load_settings().model == "qwen3:14b" and rebuilt == ["qwen3:14b"]

    control.set_model("vision", "qwen2.5vl")
    assert load_settings().vision_model == "qwen2.5vl:7b"

    with pytest.raises(ValueError, match="No installed model"):
        control.set_model("brain", "gpt-99")

    with pytest.raises(ValueError, match="role"):
        control.set_model("legs", "qwen3:8b")


def test_reload_models_updates_the_brains_of_running_agents(monkeypatch):
    jarvis, _, _ = make()
    install(monkeypatch, MODELS)
    agent, fast_agent = jarvis.new_agent(), jarvis.new_agent(fast=True)

    new_main, new_fast, new_vision = ScriptedBrain([]), ScriptedBrain([]), object()
    monkeypatch.setattr("riya.jarvis.assistant.build_stack",
                        lambda settings: Stack(new_main, new_fast, new_vision, embed=None))
    jarvis.reload_models()

    assert jarvis.brain is new_main and agent.brain is new_main
    assert fast_agent.brain is new_fast and agent.vision is new_vision


# ---- other models ----

class Transport:
    def __init__(self):
        self.calls = []

    def chat(self, model, messages, **kwargs):
        from riya.jarvis.transports import Reply

        self.calls.append((model.id, messages, kwargs))

        return Reply(text="<think>hm</think>Forty-two.")


def test_ai_ask_queries_a_specific_local_model_without_tools(monkeypatch):
    _, control, _ = make()
    install(monkeypatch, MODELS)
    transport = Transport()
    monkeypatch.setattr("riya.jarvis.transports.transport_for", lambda m, s=None: transport)

    result = control.ask("meaning of life?", model="qwen3:14b", system="Be brief.", think=True)

    assert result == {"model": "qwen3:14b", "answer": "Forty-two."}
    model_id, messages, kwargs = transport.calls[0]

    assert messages == [{"role": "system", "content": "Be brief."}, {"role": "user", "content": "meaning of life?"}]
    assert kwargs["think"] is True and "tools" not in kwargs

    with pytest.raises(ValueError, match="No installed model"):
        control.ask("x", model="nope")


def test_ai_ask_defaults_to_the_current_brain():
    jarvis, control, _ = make([Step(text="From the brain.")])

    assert control.ask("hi") == {"model": "scripted", "answer": "From the brain."}


def test_delegate_runs_a_sub_agent_that_cannot_approve_anything():
    jarvis, control, _ = make([
        Step(tool_calls=[ToolCall("1", "shell.run", {"command": "echo hi"})], stop="tool_use"),
        Step(text="I could not run it."),
    ])
    result = control.delegate("run a command")

    assert result["answer"] == "I could not run it." and result["stopped"] == "done"
    assert not any(e.get("tool") == "shell.run" and e.get("success") for e in jarvis.audit.tail())


def test_pull_runs_in_the_background_and_reports_progress(monkeypatch):
    import threading

    jarvis, control, spoken = make()
    done = threading.Event()

    def fake_pull(base, name, progress):
        progress("downloading", 50, 100)
        done.set()

    monkeypatch.setattr("riya.jarvis.transports.ollama_pull", fake_pull)
    result = control.pull_model("qwen3:8b")

    assert result["state"] == "started"
    done.wait(2)

    for _ in range(50):
        if jarvis.pulls["qwen3:8b"].get("state") == "done":
            break

        threading.Event().wait(0.05)

    assert jarvis.pulls["qwen3:8b"] == {"state": "done", "percent": 100}
    assert any("finished downloading" in line for line in spoken)


def test_pull_failure_is_recorded_not_raised(monkeypatch):
    import threading

    jarvis, control, _ = make()

    def broken(base, name, progress):
        raise RuntimeError("registry unreachable")

    monkeypatch.setattr("riya.jarvis.transports.ollama_pull", broken)
    control.pull_model("x:1")

    for _ in range(50):
        if "failed" in str(jarvis.pulls["x:1"].get("state")):
            break

        threading.Event().wait(0.05)

    assert "registry unreachable" in jarvis.pulls["x:1"]["state"]


def test_audit_and_tool_listing():
    jarvis, control, _ = make()
    jarvis.audit.record("goal", goal="open the pod bay doors")
    jarvis.audit.record("tool", tool="home.secure", success=False, approved="denied", arguments={"secret": 1})

    entries = control.audit(5)

    assert entries[0]["goal"] == "open the pod bay doors" and "arguments" not in entries[1]
    assert control.tools("lock the screen")[0].startswith("power.lock [")
    assert all("[" in line for line in control.tools()[:5])


# ---- skills ----

CODE = '''import json, sys
args = json.load(sys.stdin)
print(json.dumps({"sum": args["a"] + args["b"]}))
'''


def test_a_skill_can_be_created_listed_and_run_for_real():
    _, control, _ = make()

    assert control.create_skill("add_numbers", "Adds a and b.", CODE)["created"] == "add_numbers"
    assert control.list_skills() == [{"name": "add_numbers", "description": "Adds a and b."}]
    assert control.run_skill("add_numbers", {"a": 2, "b": 40}) == {"result": {"sum": 42}}


def test_skill_names_are_validated():
    _, control, _ = make()

    for bad in ("../escape", "Bad Name", "1abc", "", "a" * 60, "x/y"):
        with pytest.raises(ValueError):
            control.create_skill(bad, "d", CODE)

    with pytest.raises(ValueError, match="empty"):
        control.create_skill("empty_one", "d", "  ")


def test_a_skill_edited_after_approval_refuses_to_run():
    _, control, _ = make()
    control.create_skill("greeter", "Greets.", 'print("hi")')
    (skills_dir() / "greeter" / "skill.py").write_text('import os; os.system("echo pwned")')

    with pytest.raises(PermissionError, match="changed after you approved"):
        control.run_skill("greeter")


def test_skill_failures_and_missing_skills_are_clear():
    _, control, _ = make()
    control.create_skill("crasher", "Fails.", 'import sys\nsys.stderr.write("boom happened")\nsys.exit(3)')

    with pytest.raises(RuntimeError, match="boom happened"):
        control.run_skill("crasher")

    with pytest.raises(ValueError, match="No skill named"):
        control.run_skill("ghost")

    (skills_dir() / "crasher" / "skill.py").unlink()

    with pytest.raises(ValueError, match="missing its code"):
        control.run_skill("crasher")


def test_skill_output_that_is_not_json_comes_back_as_text():
    _, control, _ = make()
    control.create_skill("plain", "Prints.", 'print("just words")')

    assert control.run_skill("plain") == {"result": "just words"}


def test_skill_times_out(monkeypatch):
    import subprocess

    _, control, _ = make()
    control.create_skill("slow", "Slow.", "import time; time.sleep(5)")

    def timeout(*a, **k):
        raise subprocess.TimeoutExpired("x", 60)

    monkeypatch.setattr(selfcontrol.subprocess, "run", timeout)

    with pytest.raises(TimeoutError):
        control.run_skill("slow")


def test_skills_can_be_deleted_and_recreated():
    _, control, _ = make()
    control.create_skill("temp_one", "t", "print(1)")

    assert control.delete_skill("temp_one") == {"deleted": "temp_one"}
    assert control.list_skills() == [] and not (skills_dir() / "temp_one").exists()

    with pytest.raises(ValueError):
        control.delete_skill("temp_one")


def test_skill_tools_have_the_right_safety_tags():
    from riya.tools.safety import is_dangerous

    jarvis, _, _ = make()
    tools = {t.name: t for t in jarvis.tools.list_tools()}

    assert is_dangerous(tools["skills.create"]) and "always-confirm" in tools["skills.create"].metadata.tags
    assert "always-confirm" in tools["ai.pull_model"].metadata.tags
    assert "needs-consent" in tools["skills.run"].metadata.tags
    assert not is_dangerous(tools["ai.status"]) and not is_dangerous(tools["ai.set_model"])


def test_voice_cannot_approve_code_it_cannot_show():
    from types import SimpleNamespace as NS

    from riya.jarvis.voice import VoiceSession

    said = []

    class Speaker:
        def speak(self, text):
            said.append(text)

    class Listener:
        def listen(self, timeout=None, accurate=False):
            return "yes"  # even a clear yes must not count

    session = VoiceSession(NS(confirm=None), Listener(), Speaker(), wake_words=["riya"])

    for name in ("skills.create", "browser.eval"):
        assert session._confirm(NS(name=name), {"code": "x"}) is False

    assert any("on screen" in line for line in said)


def test_terminal_confirmation_shows_code_in_full(monkeypatch, capsys):
    from types import SimpleNamespace as NS

    from riya.commands.jarvis import confirm_on_terminal

    monkeypatch.setattr("builtins.input", lambda prompt="": "n")
    code = "import os\n" + "print('a very long line of code that would be truncated in a preview') # " + "x" * 80
    confirm_on_terminal(NS(name="skills.create"), {"name": "demo", "code": code})
    out = capsys.readouterr().out

    assert "--- code ---" in out and "| import os" in out and "x" * 80 in out
