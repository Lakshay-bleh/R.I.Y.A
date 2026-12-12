import os
import json
import types

import pytest

from riya.agent.loop import AgentLoop
from riya.agent.skills import SkillError, SkillStore, replay, substitute
from riya.ai.generation import GenerationConfig
from riya.ai.toolturn import ToolTurn, tool_spec
from riya.ai.tool_service import ToolService
from riya.local.brain import OllamaBrain, TieredBrain, action_schema, clean_schema, few_shot, make_judge, to_chat, validate
from riya.local.embeddings import OllamaEmbedder, install_memory_embedder, rank_texts, tfidf_scores
from riya.local.index import FileIndex, chunk_text
from riya.local.shortlist import shortlist
from riya.local.vision import VisionError, VisionModel, png_size
from riya.tools.api import ToolAPI
from riya.tools.definition import Tool
from riya.tools.registry import ToolRegistry
from riya.tools.safety import SafetyPolicy

SPECS = [
    {"name": "os.volume_set", "description": "Set the volume",
     "parameters": {"type": "object", "properties": {"level": {"type": "integer", "description": "0-100"}}, "required": ["level"]}},
    {"name": "os.battery", "description": "Battery level", "parameters": {"type": "object", "properties": {}}},
]


class Client:
    """Fake OllamaClient: replies come from a queue; every request is recorded."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []

    def chat(self, model, messages, fmt=None, options=None, images=None, timeout=None, keep_alive=""):
        self.requests.append({"model": model, "messages": messages, "fmt": fmt, "options": options, "images": images})
        reply = self.replies.pop(0)

        return {"message": {"content": reply if isinstance(reply, str) else json.dumps(reply)}}

    def running(self):
        return True

    def has(self, name):
        return True


# -- constrained tool calling ------------------------------------------------------------------------


def test_schema_only_allows_listed_tools_or_final():
    schema = action_schema(SPECS)
    options = schema["anyOf"]

    assert [o["properties"].get("tool", {}).get("enum") for o in options] == [["os.volume_set"], ["os.battery"], None]
    assert options[0]["properties"]["arguments"]["required"] == ["level"]
    assert options[-1]["required"] == ["final"]


def test_clean_schema_drops_unsupported_keys_and_dangling_required():
    cleaned = clean_schema({"type": "object", "additionalProperties": False, "title": "x", "required": ["ghost", "a"],
                            "properties": {"a": {"type": "string", "default": "z", "description": "d"}}})

    assert cleaned == {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]}


def test_valid_tool_call_in_one_request_with_format_and_no_think():
    client = Client({"tool": "os.volume_set", "arguments": {"level": 40}})
    brain = OllamaBrain("qwen", client)

    turn = brain.chat_with_tools([{"role": "system", "content": "sys"}, {"role": "user", "content": "volume 40"}], SPECS)

    assert turn.tool_calls[0].name == "os.volume_set" and turn.tool_calls[0].arguments == {"level": 40}
    request = client.requests[0]
    assert request["fmt"]["anyOf"] and request["model"] == "qwen" and request["options"]["temperature"] <= 0.3
    system = request["messages"][0]["content"]
    assert "Examples of replies" in system and '"tool": "os.volume_set"' in system and "os.battery" in system


def test_final_answer_becomes_text_turn():
    turn = OllamaBrain("m", Client({"final": " All done. "})).chat_with_tools([{"role": "user", "content": "x"}], SPECS)

    assert turn.text == "All done." and not turn.tool_calls


def test_bad_json_is_repaired_with_feedback_then_succeeds():
    client = Client("not json at all", {"tool": "ghost", "arguments": {}}, {"tool": "os.battery", "arguments": {}})
    brain = OllamaBrain("m", client)

    turn = brain.chat_with_tools([{"role": "user", "content": "battery"}], SPECS)

    assert turn.tool_calls[0].name == "os.battery" and brain.repairs == 2
    retry = client.requests[2]["messages"]
    assert "invalid" in retry[-1]["content"] and "must be one of" in retry[-1]["content"]
    assert retry[-2]["role"] == "assistant"


def test_gives_up_after_repairs_and_answers_honestly():
    client = Client("garbage", "garbage", "garbage")
    turn = OllamaBrain("m", client).chat_with_tools([{"role": "user", "content": "x"}], SPECS)

    assert len(client.requests) == 3 and turn.text == "garbage" and not turn.tool_calls


def test_no_tools_means_plain_chat_without_format():
    client = Client("plain summary")
    turn = OllamaBrain("m", client).chat_with_tools([{"role": "user", "content": "x"}], [])

    assert turn.text == "plain summary" and client.requests[0]["fmt"] is None


def test_validate_rules():
    names = {"a"}

    assert validate({"tool": "a", "arguments": {}}, names) is None
    assert validate({"final": "x"}, names) is None
    assert "must be one of" in validate({"tool": "b"}, names)
    assert "object" in validate([1], names)
    assert validate({"tool": "a", "arguments": "x"}, names)
    assert validate({"final": 3}, names)


def test_to_chat_replays_tool_history_as_json_and_results():
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "go"},
                {"role": "assistant", "content": "", "tool_calls": [{"id": "1", "name": "os.battery", "arguments": {}}]},
                {"role": "tool", "tool_call_id": "1", "name": "os.battery", "content": "80%"}]
    chat = to_chat(messages, SPECS)

    assert json.loads(chat[2]["content"]) == {"tool": "os.battery", "arguments": {}}
    assert chat[3] == {"role": "user", "content": "Tool result from os.battery: 80%"}


def test_few_shot_uses_schema_types():
    text = few_shot(SPECS)

    assert '"level": 30' in text and '"final"' in text


def test_agent_runs_end_to_end_on_the_local_brain():
    registry = ToolRegistry()
    registry.register(Tool(name="os.battery", description="Battery", handler=lambda: {"percent": 80},
                           metadata={"risk": "safe", "category": "os"}))
    service = ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy()))
    client = Client({"tool": "os.battery", "arguments": {}}, {"final": "Battery is 80%."})

    result = AgentLoop(OllamaBrain("m", client), service, on_event=None).run("battery?")

    assert result.success and result.summary == "Battery is 80%." and result.steps[0].output == '{"percent": 80}'


# -- two tiers ------------------------------------------------------------------------------------------


def test_tiered_brain_routes_planning_and_checking_to_the_big_model():
    fast, planner = types.SimpleNamespace(model_name="2b", chat_with_tools=lambda *a: "fast"), \
        types.SimpleNamespace(model_name="8b", chat_with_tools=lambda *a: "planner")
    brain = TieredBrain(fast, planner)
    user = {"role": "user", "content": "goal"}
    tool = {"role": "tool", "content": "x"}

    assert brain.chat_with_tools([user], SPECS) == "planner"  # first turn: plan
    assert brain.chat_with_tools([user, tool], SPECS) == "fast"  # routine step
    assert brain.chat_with_tools([user, tool, {"role": "user", "content": "Before you finish: verify the result"}], SPECS) == "planner"
    assert brain.chat_with_tools([user, tool], []) == "planner"  # final summary
    assert brain.model_name == "2b+8b"


# -- self check ---------------------------------------------------------------------------------------------


def make_service(handler):
    registry = ToolRegistry()
    registry.register(Tool(name="t.do", description="do", handler=handler, metadata={"risk": "moderate"}))

    return ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy()))


class Script:
    supports_tools = True

    def __init__(self, *turns):
        self.turns = list(turns)

    def chat_with_tools(self, messages, tools, config=None):
        return self.turns.pop(0)


def call(name):
    from riya.ai.toolturn import ToolCall

    return ToolTurn(tool_calls=[ToolCall("1", name, {})])


def test_self_check_sends_the_agent_back_when_the_goal_is_not_met():
    verdicts = iter([(False, "the file is missing"), (True, "")])
    backend = Script(call("t.do"), ToolTurn(text="done"), ToolTurn(text="verified"), ToolTurn(text="really done"),
                     ToolTurn(text="really done 2"))
    events = []
    loop = AgentLoop(backend, make_service(lambda: "ok"), on_event=lambda k, **d: events.append(k),
                     judge=lambda goal, steps, summary: next(verdicts))

    result = loop.run("make a file")

    assert "verify" in events and result.success


def test_judge_asks_the_local_model_under_a_schema():
    client = Client({"achieved": False, "reason": "no folder"})
    step = types.SimpleNamespace(tool="os.run", ok=True, output="x")
    judge = make_judge(OllamaBrain("m", client))

    assert judge("make folder", [step], "done") == (False, "no folder")
    assert client.requests[0]["fmt"]["required"] == ["achieved", "reason"]
    assert "make folder" in client.requests[0]["messages"][0]["content"]
    # unparseable verdicts never block the agent
    assert make_judge(OllamaBrain("m", Client("???")))("g", [step], "s") == (True, "")


# -- shortlist + embeddings -------------------------------------------------------------------------------------


def fake_tools(n=40):
    names = {"os.volume_set": "Set the speaker volume", "os.battery": "Battery level and charging", "os.wifi_list": "List wifi networks",
             "os.screenshot": "Take a screenshot", "riya.remember": "Remember a fact", "riya.recall": "Recall facts"}
    tools = [Tool(name=k, description=v, handler=lambda: 1) for k, v in names.items()]
    tools += [Tool(name=f"filler.tool{i}", description=f"unrelated gadget number {i}", handler=lambda: 1) for i in range(n)]

    return tools


def test_shortlist_keeps_relevant_tools_and_always_on_memory_tools_without_a_model():
    chosen = {t.name for t in shortlist("what is my battery and volume", fake_tools(), 8)}

    assert {"os.battery", "os.volume_set", "riya.recall", "riya.remember"} <= chosen and len(chosen) <= 8


def test_shortlist_returns_everything_when_few_tools():
    tools = fake_tools(0)

    assert shortlist("x", tools, 12) == tools


def test_shortlist_uses_dense_embeddings_when_available():
    class Embedder:
        def embed(self, texts):
            # "gadget" docs point away from the query; battery points at it
            return [[1.0, 0.0] if ("battery" in t.lower() or "charge" in t.lower()) else [0.0, 1.0] for t in texts]

    chosen = shortlist("charge level please", fake_tools(), 3, Embedder())

    assert "os.battery" in {t.name for t in chosen}


def test_tfidf_ranks_the_matching_text_first():
    scores = tfidf_scores("quarterly budget meeting", ["lunch menu pasta", "the quarterly budget meeting notes", "holiday photos"])

    assert scores.index(max(scores)) == 1 and scores[0] == 0


def test_rank_texts_falls_back_when_the_embedder_fails():
    from riya.local.ollama import OllamaError

    class Broken:
        def embed(self, texts):
            raise OllamaError("down")

    assert rank_texts("budget", ["budget", "pasta"], Broken())[0] > 0


def test_memory_uses_local_embeddings_then_restores(monkeypatch):
    from riya.memory import embeddings

    class Embedder:
        def embed(self, texts):
            return [[float(len(texts[0])), 1.0]]

    before = embeddings.get_embedder()

    try:
        assert install_memory_embedder(Embedder())
        assert embeddings.embed("hello") == {0: 5.0, 1: 1.0}
    finally:
        embeddings.set_embedder(None)

    assert embeddings.get_embedder() is embeddings.default_embed and before is embeddings.default_embed


# -- file index ---------------------------------------------------------------------------------------------------


@pytest.fixture
def notes(tmp_path):
    folder = tmp_path / "notes"
    folder.mkdir()
    (folder / "budget.md").write_text("The quarterly budget is 40000 rupees. Marketing gets 30 percent.")
    (folder / "trip.txt").write_text("Flight to Goa departs Friday at 6am. Hotel is Sea View.")
    (folder / "image.png").write_bytes(b"\x89PNG")
    (folder / ".hidden").mkdir()
    (folder / ".hidden" / "secret.txt").write_text("budget secret")
    (folder / "node_modules").mkdir()
    (folder / "node_modules" / "x.js").write_text("budget")

    return folder


def test_index_skips_binary_hidden_and_vendor_files(notes, tmp_path):
    index = FileIndex("t", path=tmp_path / "i.json")
    info = index.add_folder(str(notes))

    assert info["files"] == 2 and info["mode"] == "tfidf"
    assert {c["path"].split("/")[-1].split("\\")[-1] for c in index.data["chunks"]} == {"budget.md", "trip.txt"}


def test_search_finds_the_right_file_and_ask_cites_it(notes, tmp_path):
    index = FileIndex("t", path=tmp_path / "i.json")
    index.add_folder(str(notes))
    seen = {}

    def chat(messages):
        seen["system"] = messages[0]["content"]

        return "The budget is 40000 rupees (budget.md)."

    result = index.ask("what is the quarterly budget?", chat)

    assert result["answer"].startswith("The budget") and result["sources"][0].endswith("budget.md")
    assert "40000 rupees" in seen["system"] and "ONLY" in seen["system"]
    assert index.ask("zebra migration", chat)["sources"] == []  # nothing relevant: no model call, honest answer


def test_reindex_only_reads_changed_files_and_drops_deleted(notes, tmp_path):
    index = FileIndex("t", path=tmp_path / "i.json")
    index.add_folder(str(notes))

    assert index.add_folder(str(notes))["files"] == 0
    (notes / "trip.txt").unlink()
    (notes / "new.txt").write_text("fresh content about llamas")
    info = FileIndex("t", path=tmp_path / "i.json").add_folder(str(notes))  # also proves it persists

    assert info["files"] == 1 and not any("trip" in c["path"] for c in FileIndex("t", path=tmp_path / "i.json").data["chunks"])


def test_index_uses_dense_vectors_when_an_embedder_works(notes, tmp_path):
    class Embedder:
        def embed(self, texts):
            return [[1.0, 0.0] if "budget" in t.lower() else [0.0, 1.0] for t in texts]

    index = FileIndex("t", Embedder(), tmp_path / "i.json")

    assert index.add_folder(str(notes))["mode"] == "embeddings"
    assert index.search("budget please")[0]["path"].endswith("budget.md")


def test_index_missing_folder_and_chunking():
    with pytest.raises(FileNotFoundError):
        FileIndex("t", path=None).add_folder("/definitely/not/here")

    text = "\n\n".join(f"paragraph {i} " + "word " * 60 for i in range(10))
    chunks = chunk_text(text)

    assert len(chunks) > 3 and all(len(c) < 1000 for c in chunks)
    assert chunk_text("   ") == [] and chunk_text("short") == ["short"]


def test_ollama_embedder_batches():
    calls = []
    client = types.SimpleNamespace(embed=lambda m, t: calls.append(len(t)) or [[0.0]] * len(t), running=lambda: True, has=lambda n: True)
    embedder = OllamaEmbedder(client, batch=2)

    assert len(embedder.embed(["a", "b", "c"])) == 3 and calls == [2, 1] and embedder.available()


# -- skills ---------------------------------------------------------------------------------------------------------


def step(tool, args, ok=True):
    return types.SimpleNamespace(tool=tool, arguments=args, ok=ok)


def test_skill_save_requires_a_successful_last_run(tmp_path):
    store = SkillStore(tmp_path / "skills.json")

    with pytest.raises(SkillError, match="did not succeed"):
        store.save_last("x")

    store.remember_run("make note", [step("t.a", {"p": 1}), step("t.b", {}, ok=False)], False)
    with pytest.raises(SkillError):
        store.save_last("x")
    store.remember_run("make note", [step("t.a", {"p": 1}), step("t.b", {}, ok=False), step("t.c", {})], True)
    skill = store.save_last("note-routine")

    assert [s["tool"] for s in skill["steps"]] == ["t.a", "t.c"] and skill["version"] == 1  # failed steps dropped
    assert store.save("note-routine", "g", skill["steps"])["version"] == 2
    with pytest.raises(SkillError):
        store.save("bad name!", "g", skill["steps"])
    with pytest.raises(SkillError):
        store.save("empty", "g", [])
    assert store.delete("note-routine") and not store.delete("note-routine")
    with pytest.raises(SkillError, match="No skill"):
        store.get("note-routine")


def test_replay_runs_steps_substituting_parameters():
    seen = []
    service = make_service(lambda path="": seen.append(path) or f"made {path}")
    skill = {"steps": [{"tool": "t.do", "arguments": {"path": "{folder}/notes"}}, {"tool": "t.do", "arguments": {"path": "x"}}]}

    ok, results = replay(skill, service, {"folder": "/tmp/f"})

    assert ok and seen == ["/tmp/f/notes", "x"] and results[0][2] == "made /tmp/f/notes"
    assert substitute({"a": ["{n}", 2]}, {"n": 7}) == {"a": ["7", 2]}


def test_replay_stops_at_first_failure_and_refuses_never_allowed():
    ok, results = replay({"steps": [{"tool": "t.do", "arguments": {"nope": 1}}, {"tool": "t.do", "arguments": {}}]},
                         make_service(lambda: "ok"))

    assert not ok and len(results) == 1

    from riya.tools.builtin.oscontrol import OSControlTool, create_oscontrol_tools

    registry = ToolRegistry()
    registry.register_all([t for t in create_oscontrol_tools(OSControlTool(object())) if t.name == "os.run"])
    service = ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy(confirm=lambda t: True)))
    ok, results = replay({"steps": [{"tool": "os.run", "arguments": {"command": "rm -rf /"}}]}, service)

    assert not ok and "never allowed" in results[0][2]


def test_skill_run_repairs_and_keeps_the_fix(monkeypatch, tmp_path):
    from riya.agent import runtime
    from riya.agent.loop import AgentResult, Step

    store = SkillStore()
    store.save("greet", "say hi", [{"tool": "t.do", "arguments": {"bad": 1}}])
    monkeypatch.setattr(runtime, "build_skill_tools", None, raising=False)
    monkeypatch.setattr("riya.agent.toolset.build_tool_service", lambda **k: make_service(lambda: "ok"))
    monkeypatch.setattr(runtime, "get_memory", lambda: None)
    prompts = []

    def fake_agent(goal, *a, **k):
        prompts.append(goal)

        return AgentResult(goal, "fixed it", True, [Step(1, "t.do", {}, True, "ok")])

    monkeypatch.setattr(runtime, "run_agent", fake_agent)
    outcome = runtime.run_skill("greet", on_event=lambda *a, **k: None)

    assert outcome["ok"] and outcome["repaired"] and "saved routine" in prompts[0]
    assert store.get("greet")["steps"] == [{"tool": "t.do", "arguments": {}}] and store.get("greet")["version"] == 2
    assert store.get("greet")["failures"] == 1


def test_skill_run_success_counts_a_run(monkeypatch):
    from riya.agent import runtime

    SkillStore().save("ok", "g", [{"tool": "t.do", "arguments": {}}])
    monkeypatch.setattr("riya.agent.toolset.build_tool_service", lambda **k: make_service(lambda: "ok"))
    monkeypatch.setattr(runtime, "get_memory", lambda: None)

    assert runtime.run_skill("ok", on_event=lambda *a, **k: None)["summary"].endswith("1 step(s) succeeded.")
    assert SkillStore().get("ok")["runs"] == 1


def test_skill_run_asks_for_confirmation_on_dangerous_steps(monkeypatch):
    from riya.agent import runtime

    registry = ToolRegistry()
    ran = []
    registry.register(Tool(name="t.danger", description="d", handler=lambda: ran.append(1) or "x", metadata={"risk": "dangerous"}))
    monkeypatch.setattr("riya.agent.toolset.build_tool_service",
                        lambda **k: ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy())))
    monkeypatch.setattr(runtime, "get_memory", lambda: None)
    SkillStore().save("risky", "g", [{"tool": "t.danger", "arguments": {}}])
    monkeypatch.setattr(runtime, "run_agent", lambda *a, **k: types.SimpleNamespace(success=False, steps=[], summary="no"))

    runtime.run_skill("risky", confirm=lambda tool, args: False, on_event=lambda *a, **k: None)
    assert ran == []
    runtime.run_skill("risky", confirm=lambda tool, args: True, on_event=lambda *a, **k: None)
    assert ran == [1]


# -- vision ------------------------------------------------------------------------------------------------------------


def png(width=200, height=100):
    import struct

    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", width, height) + b"\x08\x02\x00\x00\x00"


def test_png_size_and_bad_image():
    assert png_size(png(640, 480)) == (640, 480)
    with pytest.raises(VisionError):
        png_size(b"JPEG")


def test_vision_describe_sends_the_image_to_the_local_model():
    client = Client("A terminal window.")
    text = VisionModel(client).describe(png(), "what is open?")

    assert text == "A terminal window." and client.requests[0]["images"] and client.requests[0]["model"] in ("moondream", "qwen3.5:4b-q4_K_M")
    assert client.requests[0]["messages"][0]["content"] == "what is open?"


def test_vision_locate_validates_the_answer():
    assert VisionModel(Client({"found": True, "x": 0.5, "y": 0.25})).locate(png(), "OK button") == (0.5, 0.25)
    assert VisionModel(Client({"found": False, "x": 0, "y": 0})).locate(png(), "x") is None
    assert VisionModel(Client({"found": True, "x": 3, "y": 0.2})).locate(png(), "x") is None
    assert VisionModel(Client("garbage")).locate(png(), "x") is None


def test_vision_without_the_model_tells_you_how_to_get_it():
    client = types.SimpleNamespace(running=lambda: True, has=lambda n: False)

    with pytest.raises(VisionError, match="riya setup local"):
        VisionModel(client).describe(png())


def test_screen_tools_screenshot_then_ask_then_click(tmp_path):
    from riya.tools.builtin.oscontrol import OSControlTool, create_oscontrol_tools

    class Backend:
        def screenshot(self, path):
            open(path, "wb").write(png(1000, 500))

    class Pointer:
        clicks = []

        def size(self):
            return (500, 250)  # HiDPI: screenshot is twice the pointer space

        def click(self, **kw):
            self.clicks.append(kw)

    pointer = Pointer()
    vision = VisionModel(Client("A desktop.", {"found": True, "x": 0.5, "y": 0.5}, {"found": True, "x": 0.5, "y": 0.5},
                                {"found": True, "x": 0.5, "y": 0.5}))
    tools = {t.name: t for t in create_oscontrol_tools(OSControlTool(Backend(), pointer, vision))}

    assert tools["os.screen_describe"].execute() == "A desktop."
    assert tools["os.find_on_screen"].execute(description="Save") == {"found": True, "x": 500, "y": 250, "screen": [1000, 500]}
    assert "250,125" in tools["os.click_on_screen"].execute(description="Save")
    assert pointer.clicks[-1]["x"] == 250 and "input:control" in tools["os.click_on_screen"].metadata.capabilities
    assert tools["os.click_on_screen"].metadata.risk == "dangerous"


def test_a_tool_argument_called_name_does_not_collide_with_the_tool_name():
    # Regression: execute_tool(name, **kwargs) raised "multiple values for argument 'name'"
    # for os.task_delete, os.startup_add, os.registry_write and any tool with a `name` input.
    got = []
    registry = ToolRegistry()
    registry.register(Tool(name="t.named", description="d", handler=lambda name: got.append(name) or name,
                           metadata={"risk": "safe"}))
    service = ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy()))

    assert service.execute_tool("t.named", name="x").value == "x"
    assert service.api.execute("t.named", name="y").value == "y"
    assert service.api.executor.execute("t.named", name="z").value == "z" and got == ["x", "y", "z"]


def test_shortlist_always_offers_the_os_run_escape_hatch():
    tools = fake_tools() + [Tool(name="os.run", description="Run any command", handler=lambda: 1)]

    assert "os.run" in {t.name for t in shortlist("make a folder and write a note", tools, 6)}


def test_agent_toolset_includes_filesystem_tools():
    from riya.agent.toolset import build_tool_service

    assert {"filesystem.mkdir", "filesystem.write", "filesystem.list"} <= {t.name for t in build_tool_service().list_tools()}


def test_filesystem_tools_expand_the_home_folder(tmp_path, monkeypatch):
    # Regression: a model passing '~/x' created a directory literally named '~'.
    from riya.tools.builtin.filesystem import FilesystemTool

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.chdir(tmp_path / ".." if False else tmp_path)
    fs = FilesystemTool()

    fs.mkdir("~/made")
    fs.write("~/made/n.txt", "hi")

    assert (tmp_path / "made" / "n.txt").read_text() == "hi" and fs.list("~/made") == ["n.txt"]
    assert fs.exists("~/made") and not (tmp_path / "~").exists()
    assert fs.read("$HOME/made/n.txt") == "hi" if os.name != "nt" else True
    assert fs.delete("~/made/n.txt") and fs.delete("~/made")


def test_ask_names_only_files_that_scored_close_to_the_best(notes, tmp_path):
    class Embedder:
        def embed(self, texts):
            return [[1.0, 0.0] if "budget" in t.lower() else [0.7, 0.7] for t in texts]

    index = FileIndex("t", Embedder(), tmp_path / "i.json")
    index.add_folder(str(notes))
    result = index.ask("budget?", lambda m: "answer")

    assert [s.split("/")[-1].split("\\")[-1] for s in result["sources"]] == ["budget.md"]


def test_agent_lets_only_network_tools_reach_the_network_while_offline():
    from riya.local import policy

    seen = {}
    registry = ToolRegistry()
    registry.register(Tool(name="t.web", description="fetch", handler=lambda: seen.setdefault("web", policy._state["allow"]),
                           metadata={"risk": "safe", "capabilities": ["network", "read"]}))
    registry.register(Tool(name="t.local", description="local", handler=lambda: seen.setdefault("local", policy._state["allow"]),
                           metadata={"risk": "safe", "capabilities": ["read"]}))
    service = ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy()))
    from riya.ai.toolturn import ToolCall

    backend = Script(ToolTurn(tool_calls=[ToolCall("1", "t.web", {}), ToolCall("2", "t.local", {})]), ToolTurn(text="ok"))
    AgentLoop(backend, service, on_event=None).run("x")

    assert seen == {"web": 1, "local": 0}
