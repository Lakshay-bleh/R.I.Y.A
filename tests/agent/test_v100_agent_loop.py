import json

import pytest

from riya.agent.adapter import JsonToolBackend, extract_json
from riya.agent.audit import AuditLog, redact
from riya.agent.loop import AgentLoop
from riya.ai.response import ModelResponse
from riya.ai.toolturn import ToolCall, ToolTurn
from riya.tools.builtin.oscontrol import OSControlTool, create_oscontrol_tools
from riya.tools.definition import Tool
from riya.tools.never_allowed import blocked_reason, check_call
from riya.agent.toolset import build_tool_service
from riya.ai.tool_service import ToolService
from riya.tools.api import ToolAPI
from riya.tools.registry import ToolRegistry
from riya.tools.safety import SafetyPolicy


class Script:
    """A backend that replays prepared turns and records what it was sent."""

    supports_tools = True

    def __init__(self, *turns):
        self.turns = list(turns)
        self.seen = []

    def chat_with_tools(self, messages, tools, config=None):
        self.seen.append((list(messages), list(tools)))

        return self.turns.pop(0)


def call(name, **arguments):
    return ToolTurn(tool_calls=[ToolCall(f"id_{name}", name, arguments)])


def final(text):
    return ToolTurn(text=text)


def make_service(handlers: dict, risks: dict):
    registry = ToolRegistry()

    for name, handler in handlers.items():
        registry.register(Tool(
            name=name, description=f"test tool {name}", handler=handler,
            metadata={"risk": risks.get(name, "safe"), "category": "test"}))

    return ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy()))


class Memory:
    def __init__(self, facts=()):
        self.facts = list(facts)
        self.saved = []

    def recall(self, query, limit=5):
        return self.facts

    def remember(self, value, importance=1, tags=None):
        self.saved.append((value, tags))


@pytest.fixture
def audit(tmp_path):
    return AuditLog(tmp_path / "audit.jsonl")


def run(backend, service, goal="do it", confirm=None, autonomous=False, audit=None, memory=None, steps=6):
    events = []
    loop = AgentLoop(backend, service, memory=memory, confirm=confirm, autonomous=autonomous, max_steps=steps,
                     on_event=lambda kind, **d: events.append((kind, d)), audit=audit)

    return loop.run(goal), events


def test_runs_tool_observes_result_and_summarises(audit):
    service = make_service({"t.read": lambda: "42"}, {})
    backend = Script(call("t.read"), final("It is 42."))

    result, events = run(backend, service, audit=audit)

    assert result.success and result.summary == "It is 42."
    assert [s.tool for s in result.steps] == ["t.read"]
    # the model saw the tool result in the next request
    last_messages = backend.seen[1][0]
    assert last_messages[-1] == {"role": "tool", "tool_call_id": "id_t.read", "name": "t.read", "content": "42"}
    assert [k for k, _ in events if k in ("call", "result")] == ["call", "result"]


def test_failed_step_is_reported_to_the_model_so_it_can_retry(audit):
    attempts = []

    def flaky(n=0):
        attempts.append(n)

        if n == 0:
            raise RuntimeError("first try fails")

        return "worked"

    service = make_service({"t.flaky": flaky}, {})
    backend = Script(call("t.flaky", n=0), call("t.flaky", n=1), final("Done on retry."))

    result, _ = run(backend, service, audit=audit)

    assert attempts == [0, 1]
    assert [s.ok for s in result.steps] == [False, True]
    assert "first try fails" in backend.seen[1][0][-1]["content"]
    assert result.success


def test_dangerous_tool_is_declined_without_confirmation(audit):
    ran = []
    service = make_service({"t.wipe": lambda: ran.append(1)}, {"t.wipe": "dangerous"})
    backend = Script(call("t.wipe"), final("Could not."))

    result, _ = run(backend, service, confirm=None, audit=audit)

    assert ran == [] and not result.steps[0].ok
    assert "has not been approved" in result.steps[0].output or "declined" in result.steps[0].output


def test_dangerous_tool_runs_only_after_user_says_yes(audit):
    ran = []
    asked = []
    service = make_service({"t.danger": lambda x=1: ran.append(x) or "ran"}, {"t.danger": "dangerous"})

    def yes(tool, arguments):
        asked.append((tool.name, dict(arguments)))

        return True

    result, _ = run(Script(call("t.danger", x=7), final("ok")), service, confirm=yes, audit=audit)

    assert asked == [("t.danger", {"x": 7})] and ran == [7] and result.steps[0].ok


def test_user_saying_no_blocks_the_tool(audit):
    ran = []
    service = make_service({"t.danger": lambda: ran.append(1)}, {"t.danger": "dangerous"})

    result, _ = run(Script(call("t.danger"), final("Declined.")), service, confirm=lambda t, a: False, audit=audit)

    assert ran == [] and not result.steps[0].ok
    assert {e["event"] for e in audit.tail()} >= {"declined"}


def test_autonomous_mode_skips_confirmation(audit):
    ran = []
    service = make_service({"t.danger": lambda: ran.append(1) or "ran"}, {"t.danger": "dangerous"})

    result, _ = run(Script(call("t.danger"), final("ok")), service, autonomous=True, audit=audit)

    assert ran == [1] and result.steps[0].ok
    assert "auto_approved" in {e["event"] for e in audit.tail()}


def test_autonomous_mode_still_blocks_never_allowed_commands(audit):
    registry = ToolRegistry()

    for tool in create_oscontrol_tools(OSControlTool(backend=object())):
        if tool.name == "os.run":
            registry.register(tool)

    service = ToolService(api=ToolAPI(registry=registry, safety=SafetyPolicy()))
    backend = Script(call("os.run", command="rm -rf /"), final("Refused."))

    result, events = run(backend, service, autonomous=True, audit=audit)

    assert not result.steps[0].ok and "never allowed" in result.steps[0].output
    assert any(k == "blocked" for k, _ in events)
    assert "blocked" in {e["event"] for e in audit.tail()}


def test_os_run_handler_itself_refuses_never_allowed(tmp_path):
    from riya.osctl.base import OSControlError

    with pytest.raises(OSControlError, match="never allowed"):
        OSControlTool(backend=object()).run("mkfs.ext4 /dev/sda1")


@pytest.mark.parametrize("command", [
    "rm -rf /", "rm -rf ~", "rm -rf --no-preserve-root /", "sudo mkfs.ext4 /dev/sda1", "wipefs -a /dev/sda",
    "dd if=/dev/zero of=/dev/sda bs=1M", "format C:", "Format-Volume -DriveLetter C", "Clear-Disk -Number 0",
    "diskutil eraseDisk APFS x disk0", ":(){ :|:& };:", "rd /s /q C:\\", "Remove-Item -Recurse -Force C:\\",
])
def test_never_allowed_list_catches_disk_wipes(command):
    assert blocked_reason(command)


@pytest.mark.parametrize("command", [
    "rm -rf ./build", "rm -rf /tmp/riya-test", "ls /", "echo format", "Remove-Item C:\\Users\\me\\old.txt",
    "dd if=a.img of=b.img", "shutdown /r",
])
def test_ordinary_commands_are_not_blocked(command):
    assert blocked_reason(command) is None


def test_check_call_only_inspects_command_tools():
    assert check_call("os.run", {"command": "mkfs /dev/sda"})
    assert check_call("notes.write", {"text": "mkfs /dev/sda"}) is None


def test_unknown_tool_and_bad_arguments_do_not_crash(audit):
    service = make_service({"t.one": lambda a: a}, {})
    backend = Script(
        ToolTurn(tool_calls=[ToolCall("1", "ghost", {}), ToolCall("2", "t.one", {"wrong": 1})]),
        final("done"))

    result, _ = run(backend, service, audit=audit)

    assert [s.ok for s in result.steps] == [False, False]
    assert "No tool named" in result.steps[0].output


def test_step_budget_stops_and_summarises_honestly(audit):
    service = make_service({"t.loop": lambda: "again"}, {})
    backend = Script(call("t.loop"), call("t.loop"), final("Only got partway."))

    result, _ = run(backend, service, steps=2, audit=audit)

    assert result.stopped == "budget" and not result.success
    assert len(result.steps) == 2
    assert result.summary == "Only got partway."
    # the final summary request must not offer tools
    assert backend.seen[-1][1] == []


def test_extra_calls_in_a_budget_exhausting_turn_get_skipped_results(audit):
    service = make_service({"t.a": lambda: "a"}, {})
    turn = ToolTurn(tool_calls=[ToolCall("1", "t.a", {}), ToolCall("2", "t.a", {})])
    backend = Script(turn, final("wrap up"))

    result, _ = run(backend, service, steps=1, audit=audit)

    tool_messages = [m for m in backend.seen[-1][0] if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in tool_messages] == ["1", "2"]
    assert "skipped" in tool_messages[1]["content"]


def test_changes_are_verified_once_before_finishing(audit):
    service = make_service({"t.set": lambda: "set", "t.get": lambda: "value"}, {"t.set": "moderate"})
    backend = Script(call("t.set"), final("All done."), call("t.get"), final("Verified: value."))

    result, events = run(backend, service, audit=audit)

    assert [s.tool for s in result.steps] == ["t.set", "t.get"]
    assert result.summary == "Verified: value."
    assert any(k == "verify" for k, _ in events)
    assert "verify the result" in backend.seen[2][0][-1]["content"]


def test_read_only_goal_is_not_nagged_to_verify(audit):
    service = make_service({"t.get": lambda: "v"}, {})
    backend = Script(call("t.get"), final("v"))

    result, events = run(backend, service, audit=audit)

    assert not any(k == "verify" for k, _ in events) and result.success


def test_memory_is_recalled_into_prompt_and_outcome_saved(audit):
    memory = Memory(["The user's wifi is HomeNet"])
    service = make_service({"t.get": lambda: "v"}, {})
    backend = Script(call("t.get"), final("Checked."))

    result, _ = run(backend, service, goal="check wifi", audit=audit, memory=memory)

    assert "HomeNet" in backend.seen[0][0][0]["content"]
    assert memory.saved and "check wifi" in memory.saved[0][0] and "Checked." in memory.saved[0][0]
    assert memory.saved[0][1] == ["agent", "outcome"]


def test_backend_crash_becomes_a_clear_failed_result(audit):
    class Broken:
        supports_tools = True

        def chat_with_tools(self, *a, **k):
            raise RuntimeError("API down")

    result, _ = run(Broken(), make_service({}, {}), audit=audit)

    assert not result.success and "API down" in result.summary and result.stopped == "error"


def test_confirm_callback_is_restored_after_run(audit):
    service = make_service({"t.get": lambda: "v"}, {})
    marker = lambda tool: True
    service.api.safety.confirm = marker

    run(Script(final("hi")), service, audit=audit)

    assert service.api.safety.confirm is marker


def test_audit_log_records_goal_tools_and_redacts_secrets(audit):
    service = make_service({"t.login": lambda password="": "ok"}, {})
    run(Script(call("t.login", password="hunter2"), final("done")), service, goal="log in", audit=audit)

    text = (audit.path).read_text()
    entries = [json.loads(line) for line in text.splitlines()]

    assert [e["event"] for e in entries] == ["goal", "tool", "finished"]
    assert "hunter2" not in text
    assert redact({"api_key": "x", "n": 1}) == {"api_key": "***", "n": 1}


def test_agent_service_includes_os_and_memory_tools():
    names = {t.name for t in build_tool_service(memory=Memory()).list_tools()}

    assert {"os.volume_set", "os.run", "os.wifi_list", "riya.remember", "app.open", "system.info"} <= names
    assert "process.kill" not in names


# -- local model fallback (no native tool calling) -----------------------------


class TextBackend:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.sent = []

    def chat(self, messages, config):
        self.sent.append(messages)

        return ModelResponse(text=self.replies.pop(0))


def test_json_adapter_parses_tool_and_final_replies():
    backend = TextBackend('Sure.\n```json\n{"tool": "t.get", "arguments": {"a": 1}}\n```', '{"final": "All good"}')
    adapter = JsonToolBackend(backend)
    specs = [{"name": "t.get", "description": "get", "parameters": {"properties": {"a": {"type": "integer"}}}}]
    messages = [{"role": "system", "content": "sys"}, {"role": "user", "content": "go"}]

    first = adapter.chat_with_tools(messages, specs)
    second = adapter.chat_with_tools(messages, specs)

    assert first.tool_calls[0].name == "t.get" and first.tool_calls[0].arguments == {"a": 1}
    assert second.text == "All good" and not second.tool_calls
    assert "t.get(a: integer)" in backend.sent[0][0]["content"]


def test_json_adapter_treats_plain_text_as_final():
    turn = JsonToolBackend(TextBackend("I cannot do that.")).chat_with_tools(
        [{"role": "user", "content": "x"}], [])

    assert turn.text == "I cannot do that." and not turn.tool_calls


def test_json_adapter_strips_think_blocks_and_noise():
    assert extract_json('<think>hmm {"tool": "no"}</think> ok {"final": "yes"} bye') == {"final": "yes"}


def test_agent_wraps_backends_without_tool_support_automatically(audit):
    service = make_service({"t.get": lambda: "7"}, {})
    backend = TextBackend('{"tool": "t.get", "arguments": {}}', '{"final": "seven"}')

    result, _ = run(backend, service, audit=audit)

    assert result.summary == "seven" and result.steps[0].output == "7"
