import sys

import pytest

from riya.jarvis.assistant import PROACTIVE_ID, Jarvis
from riya.jarvis.brain import ScriptedBrain, Step, ToolCall
from riya.jarvis.settings import JarvisSettings


class QuietSpeaker:
    def __init__(self):
        self.said = []

    def available(self):
        return True

    def speak(self, text):
        self.said.append(text)


def use(name, args=None, id="1"):
    return Step(tool_calls=[ToolCall(id, name, args or {})], stop="tool_use")


def make(steps, **settings):
    spoken = []
    jarvis = Jarvis(
        JarvisSettings(**settings),
        brain=ScriptedBrain(steps),
        speaker=QuietSpeaker(),
        out=spoken.append,
    )

    return jarvis, spoken


def names(jarvis):
    return {t.name for t in jarvis.tools.list_tools()}


def test_default_toolset_covers_laptop_web_hardware_and_assistant():
    jarvis, _ = make([])
    have = names(jarvis)

    for expected in ("screen.capture", "input.click", "input.type", "clipboard.get", "audio.volume",
                     "power.lock", "shell.run", "web.search", "web.fetch", "filesystem.read",
                     "filesystem.write", "app.open", "app.close", "process.list", "system.status",
                     "time.now", "schedule.add", "voice.say", "hardware.wake_on_lan"):
        assert expected in have, expected

    # Raw PID killing stays out of the model's reach.
    assert "process.kill" not in have
    # Smart home appears only once it is configured.
    assert not any(n.startswith("home.") for n in have)


def test_home_tools_appear_when_configured():
    jarvis, _ = make([], ha_url="http://ha.local:8123", ha_token="t")

    assert {"home.turn_on", "home.secure", "home.list"} <= names(jarvis)


def test_memory_tools_only_with_memory():
    class Memory:
        stored = []
        def remember(self, text, importance=1): self.stored.append(text)
        def recall(self, query, limit=5): return ["fact"]

    jarvis = Jarvis(JarvisSettings(), brain=ScriptedBrain([]), speaker=QuietSpeaker(), memory=Memory())

    assert {"memory.remember", "memory.recall"} <= names(jarvis)
    assert "memory.remember" not in names(make([])[0])


def test_every_tool_has_a_schema_when_it_takes_arguments():
    import inspect

    jarvis, _ = make([], ha_url="http://x", ha_token="t")

    for tool in jarvis.tools.list_tools():
        if inspect.signature(tool.handler).parameters:
            assert tool.input_schema.get("properties"), tool.name


def test_legacy_tools_gained_derived_schemas():
    jarvis, _ = make([])
    read = jarvis.tools.get_tool("filesystem.read")

    assert "path" in read.input_schema["properties"] and "path" in read.input_schema["required"]


def test_a_real_multi_step_task_over_real_tools(tmp_path):
    target = tmp_path / "note.txt"
    jarvis, _ = make([
        use("time.now"),
        use("filesystem.write", {"path": str(target), "content": "hello"}, "2"),
        Step(text="I saved a note."),
    ], autonomy="autonomous")
    result = jarvis.new_agent().run("write me a note")

    assert result.stopped == "done" and result.answer == "I saved a note."
    assert target.read_text() == "hello"
    assert [c["tool"] for c in result.tool_calls] == ["time.now", "filesystem.write"]


def test_supervised_mode_blocks_file_writes_without_approval(tmp_path):
    target = tmp_path / "note.txt"
    jarvis, _ = make([use("filesystem.write", {"path": str(target), "content": "x"}), Step(text="could not")])
    result = jarvis.new_agent().run("write me a note")

    assert not target.exists() and result.tool_calls[0]["approved"] == "denied"


def test_shell_refuses_catastrophe_even_when_autonomous():
    jarvis, _ = make([use("shell.run", {"command": "rm -rf /"}), Step(text="refused")], autonomy="autonomous")
    result = jarvis.new_agent().run("clean up")

    assert "looks destructive" in result.tool_calls[0]["result"] and not result.tool_calls[0]["success"]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX echo output")
def test_shell_runs_when_approved():
    jarvis, _ = make([use("shell.run", {"command": "echo hi"}), Step(text="said hi")])
    result = jarvis.new_agent(confirm=lambda t, a: True).run("say hi")

    assert '"stdout": "hi\\n"' in result.tool_calls[0]["result"]


def test_schedule_tool_creates_a_task_that_runs_later_unattended():
    jarvis, spoken = make([
        use("schedule.add", {"goal": "Tell the user to stretch", "in_minutes": 10}),
        Step(text="I'll remind you in ten minutes."),
        # later, when the task fires:
        use("voice.say", {"text": "Time to stretch."}),
        Step(text="Reminded."),
    ])
    result = jarvis.new_agent().run("remind me to stretch in 10 minutes")

    assert result.answer.startswith("I'll remind you")

    task = jarvis.scheduler.list()[0]
    jarvis.run_task(task)

    assert spoken == ["Time to stretch."]  # said once via voice.say, closing reply not repeated
    assert jarvis.speaker.said == ["Time to stretch."]


def test_scheduled_run_cannot_approve_dangerous_actions():
    jarvis, spoken = make([use("shell.run", {"command": "echo hi"}), Step(text="I could not run it.")])
    task = jarvis.scheduler.add("do something risky", in_seconds=1)
    jarvis.run_task(task)

    assert spoken == ["I could not run it."]
    assert not any(e.get("tool") == "shell.run" and e.get("success") for e in jarvis.audit.tail())


def test_proactive_check_stays_silent_when_nothing_is_wrong():
    jarvis, spoken = make([Step(text="NOTHING")])
    task = jarvis.scheduler.add("check", every_seconds=3600, task_id=PROACTIVE_ID)
    jarvis.run_task(task)

    assert spoken == []


def test_proactive_check_speaks_when_something_is_wrong():
    jarvis, spoken = make([Step(text="Your battery is at 4 percent.")])
    task = jarvis.scheduler.add("check", every_seconds=3600, task_id=PROACTIVE_ID)
    jarvis.run_task(task)

    assert spoken == ["Your battery is at 4 percent."]


def test_start_background_seeds_and_removes_the_proactive_task():
    jarvis, _ = make([], proactive_minutes=30)
    jarvis.start_background()

    try:
        assert [t.id for t in jarvis.scheduler.list()] == [PROACTIVE_ID]
        assert jarvis.scheduler.list()[0].every == 1800

        jarvis.settings.proactive_minutes = 0
        jarvis.start_background()
        assert jarvis.scheduler.list() == []
    finally:
        jarvis.stop_background()


def test_user_name_reaches_the_prompt():
    jarvis, _ = make([], user_name="Lakshay")

    assert "Lakshay" in jarvis.new_agent().system_prompt


def test_audit_log_records_the_session():
    jarvis, _ = make([use("time.now"), Step(text="It is now.")])
    jarvis.new_agent().run("what time is it")

    assert [e["event"] for e in jarvis.audit.tail()] == ["goal", "tool", "answer"]


# ---- local stack wiring ----

def test_background_checks_use_the_fast_model_and_chat_uses_the_main_one():
    main = ScriptedBrain([Step(text="main answer")])
    fast = ScriptedBrain([Step(text="NOTHING")])
    jarvis = Jarvis(JarvisSettings(), brain=main, speaker=QuietSpeaker(), out=lambda t: None)
    jarvis.fast = fast

    jarvis.new_agent().run("hello")
    jarvis.run_task(jarvis.scheduler.add("check", every_seconds=3600, task_id=PROACTIVE_ID))

    assert len(main.calls) == 1 and len(fast.calls) == 1


def test_jarvis_builds_its_models_from_the_local_stack():
    from riya.jarvis.brain import Stack, Vision

    vision = Vision.__new__(Vision)
    stack = Stack(brain=ScriptedBrain([]), fast=ScriptedBrain([]), vision=vision, embed=None)
    jarvis = Jarvis(JarvisSettings(), stack=stack, speaker=QuietSpeaker())

    assert jarvis.brain is stack.brain and jarvis.fast is stack.fast and jarvis.vision is vision
    assert jarvis.new_agent().vision is vision


def test_a_local_embedding_model_upgrades_memory_search(monkeypatch):
    from riya.jarvis import assistant
    from riya.jarvis.models import LocalModel
    from riya.memory import embeddings

    calls = []

    class Transport:
        def embed(self, model, texts):
            calls.append(texts)
            return [[1.0, 0.0] if "cat" in texts[0] else [0.0, 1.0]]

    monkeypatch.setattr("riya.jarvis.transports.transport_for", lambda model, settings=None: Transport())
    embeddings.set_embedder(None)

    try:
        assert assistant.install_embedder(LocalModel("nomic-embed-text", "ollama", "x", embedding=True))
        assert embeddings.embed("a cat")[0] == 1.0

        before = len(calls)
        embeddings.embed("a cat")
        assert len(calls) == before  # cached: memory search embeds every memory per query
    finally:
        embeddings.set_embedder(None)


def test_a_dead_embedding_server_falls_back_to_word_overlap(monkeypatch):
    from riya.jarvis import assistant
    from riya.jarvis.models import LocalModel
    from riya.memory import embeddings

    state = {"alive": True}

    class Transport:
        def embed(self, model, texts):
            if not state["alive"]:
                raise ConnectionError("gone")
            return [[1.0, 0.0]]

    monkeypatch.setattr("riya.jarvis.transports.transport_for", lambda model, settings=None: Transport())
    embeddings.set_embedder(None)

    try:
        assert assistant.install_embedder(LocalModel("e", "ollama", "x"))
        state["alive"] = False
        embeddings.embed("some new text")

        assert embeddings.get_embedder() is embeddings.default_embed
    finally:
        embeddings.set_embedder(None)


def test_embedder_is_not_installed_if_the_model_does_not_respond(monkeypatch):
    from riya.jarvis import assistant
    from riya.jarvis.models import LocalModel
    from riya.memory import embeddings

    class Transport:
        def embed(self, model, texts):
            raise ConnectionError("down")

    monkeypatch.setattr("riya.jarvis.transports.transport_for", lambda model, settings=None: Transport())

    assert not assistant.install_embedder(LocalModel("e", "ollama", "x"))
    assert embeddings.get_embedder() is embeddings.default_embed
