"""1.16: a spoken note is folded into the running task by a small combiner; a rolling summary keeps the context small."""

import threading
import time

from riya.agent.audit import AuditLog
from riya.agent.loop import AgentLoop
from riya.ai.tool_service import ToolService
from riya.ai.toolturn import ToolCall, ToolTurn
from riya.combiner import Combiner, RollingSummary, merge_fallback
from riya.daemon.server import Job
from riya.tools.api import ToolAPI
from riya.tools.definition import Tool
from riya.tools.registry import ToolRegistry
from riya.tools.safety import SafetyPolicy


def test_the_rolling_summary_stays_small_and_keeps_the_newest_steps():
    summary = RollingSummary(compress=lambda text: "did several searches", keep=3)

    for number in range(40):
        summary.add(f"Step {number}")

    text = summary.text()

    assert len(summary.lines) <= 6 and "Step 39" in text and "Earlier: did several searches" in text and len(text) < 700

    plain = RollingSummary(keep=2)

    for number in range(30):
        plain.add(f"Reading page {number}")

    assert "Reading page 29" in plain.text() and len(plain.text()) <= 700 and plain.older.startswith("...")


class Client:
    def __init__(self, reply="", fail=False):
        self.reply, self.fail, self.prompts = reply, fail, []

    def models(self):
        return [{"name": "qwen3.5:2b-q4_K_M", "size_gb": 1.9}]

    def chat(self, model, messages, fmt=None, options=None, keep_alive=""):
        self.prompts.append(messages[0]["content"])

        if self.fail:
            raise TimeoutError("slow")

        return {"message": {"content": self.reply}}


def test_merge_asks_the_model_with_goal_summary_and_note():
    client = Client("Find flights to Goa and also check the weather there, skipping the search already done.")
    text = Combiner(client).merge("find flights to Goa", "Searching the web for flights", "also check the weather")

    assert "weather" in text and "find flights to Goa" in client.prompts[0] and "Searching the web" in client.prompts[0]


def test_merge_falls_back_when_the_model_is_slow_or_drops_the_note():
    goal, done, note = "find flights to Goa", "Searching the web", "check the weather"
    expected = merge_fallback(goal, done, note)

    assert Combiner(Client(fail=True)).merge(goal, done, note) == expected
    assert Combiner(Client("Find flights to Goa.")).merge(goal, done, note) == expected  # the note was lost: not trusted
    assert "check the weather" in expected and "do not repeat" in expected


def test_a_job_hands_notes_to_the_agent_once():
    job = Job("x", False)
    job.add_note("one")
    job.add_note("two")

    assert job.take_notes() == ["one", "two"] and job.take_notes() == []


class Script:
    supports_tools = True

    def __init__(self, *turns):
        self.turns, self.seen = list(turns), []

    def chat_with_tools(self, messages, tools, config=None):
        self.seen.append([dict(m) for m in messages])

        return self.turns.pop(0)


def test_the_running_agent_picks_up_a_note_at_its_next_step(tmp_path):
    registry = ToolRegistry()
    registry.register(Tool(name="t.read", description="read", handler=lambda: "42", metadata={"risk": "safe", "category": "test"}))
    service = ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy()))
    inbox = [[], ["Read it and also double it."], []]
    backend = Script(ToolTurn(tool_calls=[ToolCall("1", "t.read", {})]), ToolTurn(tool_calls=[ToolCall("2", "t.read", {})]), ToolTurn(text="84"))
    events = []
    loop = AgentLoop(backend, service, max_steps=5, on_event=lambda kind, **d: events.append(kind), audit=AuditLog(tmp_path / "a.jsonl"),
                     inbox=lambda: inbox.pop(0) if inbox else [])
    loop.run("read the number")

    assert "note" in events
    assert not any("double it" in str(m.get("content")) for m in backend.seen[0])
    assert any("double it" in str(m.get("content")) and m["role"] == "user" for m in backend.seen[1])
