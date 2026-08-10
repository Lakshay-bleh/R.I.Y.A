import pytest

from riya.tools import Tool, ToolAPI, ToolMetadata
from riya.tools.lifecycle import (
    Lifecycle,
    LifecycleError,
    ToolEvent,
    ToolState,
    can_transition,
)


def make_tool(name="read_file"):
    return Tool(
        name=name,
        description=f"The {name} tool.",
        handler=lambda *a, **k: "ok",
        metadata=ToolMetadata(category="filesystem"),
    )


# ============================================================
# v0.8.9 STATES AND TRANSITIONS
# ============================================================


def test_states_exist():
    assert ToolState.REGISTERED.value == "registered"
    assert ToolState.ENABLED.value == "enabled"
    assert ToolState.DISABLED.value == "disabled"
    assert ToolState.REMOVED.value == "removed"


def test_sensible_transitions_are_allowed():
    assert can_transition(ToolState.REGISTERED, ToolState.ENABLED)
    assert can_transition(ToolState.ENABLED, ToolState.DISABLED)
    assert can_transition(ToolState.DISABLED, ToolState.ENABLED)
    assert can_transition(ToolState.ENABLED, ToolState.REMOVED)


def test_removal_is_terminal():
    assert not can_transition(ToolState.REMOVED, ToolState.ENABLED)
    assert not can_transition(ToolState.REMOVED, ToolState.REGISTERED)


def test_set_state_tracks_a_tool():
    lifecycle = Lifecycle()

    lifecycle.set_state("read_file", ToolState.REGISTERED)

    assert lifecycle.state("read_file") == ToolState.REGISTERED


def test_unknown_tool_has_no_state():
    assert Lifecycle().state("nope") is None


def test_impossible_transition_raises():
    lifecycle = Lifecycle()

    lifecycle.set_state("read_file", ToolState.REGISTERED)
    lifecycle.set_state("read_file", ToolState.REMOVED)

    with pytest.raises(LifecycleError):
        lifecycle.set_state("read_file", ToolState.ENABLED)


def test_force_overrides_the_transition_rules():
    lifecycle = Lifecycle()

    lifecycle.set_state("read_file", ToolState.REMOVED)

    lifecycle.set_state("read_file", ToolState.ENABLED, force=True)

    assert lifecycle.state("read_file") == ToolState.ENABLED


def test_forget_stops_tracking():
    lifecycle = Lifecycle()

    lifecycle.set_state("read_file", ToolState.ENABLED)

    assert lifecycle.forget("read_file")
    assert lifecycle.state("read_file") is None
    assert not lifecycle.forget("read_file")


def test_states_returns_a_copy():
    lifecycle = Lifecycle()

    lifecycle.set_state("read_file", ToolState.ENABLED)

    snapshot = lifecycle.states()
    snapshot["read_file"] = ToolState.REMOVED

    assert lifecycle.state("read_file") == ToolState.ENABLED


# ============================================================
# LISTENERS
# ============================================================


def test_listener_is_called():
    lifecycle = Lifecycle()

    seen = []

    lifecycle.on(ToolEvent.REGISTERED, seen.append)

    lifecycle.emit(ToolEvent.REGISTERED, "read_file")

    assert len(seen) == 1
    assert seen[0]["tool"] == "read_file"


def test_listener_only_hears_its_event():
    lifecycle = Lifecycle()

    seen = []

    lifecycle.on(ToolEvent.ENABLED, seen.append)

    lifecycle.emit(ToolEvent.REMOVED, "read_file")

    assert seen == []


def test_off_returns_false_for_an_unknown_listener():
    lifecycle = Lifecycle()

    lifecycle.on(ToolEvent.REGISTERED, lambda record: None)

    assert lifecycle.off(ToolEvent.REGISTERED, lambda r: None) is False


def test_off_accepts_a_bound_method():
    # seen.append compares equal each time it is looked up, so passing
    # it again is enough to identify the listener.
    lifecycle = Lifecycle()

    seen = []

    lifecycle.on(ToolEvent.REGISTERED, seen.append)

    assert lifecycle.off(ToolEvent.REGISTERED, seen.append) is True

    lifecycle.emit(ToolEvent.REGISTERED, "read_file")

    assert seen == []


def test_off_removes_the_exact_listener():
    lifecycle = Lifecycle()

    seen = []

    def listener(record):
        seen.append(record)

    lifecycle.on(ToolEvent.REGISTERED, listener)

    assert lifecycle.off(ToolEvent.REGISTERED, listener)

    lifecycle.emit(ToolEvent.REGISTERED, "read_file")

    assert seen == []


def test_a_broken_listener_does_not_break_the_emit():
    lifecycle = Lifecycle()

    seen = []

    def broken(record):
        raise RuntimeError("listener bug")

    lifecycle.on(ToolEvent.REGISTERED, broken)
    lifecycle.on(ToolEvent.REGISTERED, seen.append)

    lifecycle.emit(ToolEvent.REGISTERED, "read_file")

    assert len(seen) == 1


def test_listener_must_be_callable():
    with pytest.raises(ValueError):
        Lifecycle().on(ToolEvent.REGISTERED, "not callable")


# ============================================================
# HISTORY
# ============================================================


def test_history_records_events():
    lifecycle = Lifecycle()

    lifecycle.emit(ToolEvent.REGISTERED, "read_file")
    lifecycle.emit(ToolEvent.REMOVED, "read_file")

    assert len(lifecycle.history()) == 2


def test_history_filters():
    lifecycle = Lifecycle()

    lifecycle.emit(ToolEvent.REGISTERED, "read_file")
    lifecycle.emit(ToolEvent.REGISTERED, "write_file")
    lifecycle.emit(ToolEvent.REMOVED, "read_file")

    assert len(lifecycle.history(event=ToolEvent.REGISTERED)) == 2
    assert len(lifecycle.history(name="read_file")) == 2
    assert len(
        lifecycle.history(
            event=ToolEvent.REMOVED,
            name="read_file",
        )
    ) == 1


def test_clear_history():
    lifecycle = Lifecycle()

    lifecycle.emit(ToolEvent.REGISTERED, "read_file")

    assert lifecycle.clear_history() == 1
    assert lifecycle.history() == []


# ============================================================
# v0.8.10 REGISTER / ENABLE / DISABLE / REMOVE
# ============================================================


def test_register_sets_state_and_emits():
    api = ToolAPI()

    seen = []

    api.on(ToolEvent.REGISTERED, seen.append)

    api.register(make_tool())

    assert api.state("read_file") == ToolState.ENABLED
    assert len(seen) == 1


def test_disable_and_enable_move_state():
    api = ToolAPI()

    api.register(make_tool())

    api.disable("read_file")

    assert api.state("read_file") == ToolState.DISABLED
    assert not api.get("read_file").is_enabled()

    api.enable("read_file")

    assert api.state("read_file") == ToolState.ENABLED
    assert api.get("read_file").is_enabled()


def test_enable_unknown_tool_returns_false():
    api = ToolAPI()

    assert api.enable("nope") is False
    assert api.disable("nope") is False


def test_remove_sets_removed_state():
    api = ToolAPI()

    api.register(make_tool())

    assert api.remove("read_file")
    assert api.state("read_file") == ToolState.REMOVED


def test_remove_unknown_tool_returns_false():
    api = ToolAPI()

    assert api.remove("nope") is False


def test_clear_removes_every_tool():
    api = ToolAPI()

    api.register_all([make_tool("a"), make_tool("b")])

    assert api.clear() == 2
    assert api.state("a") == ToolState.REMOVED
    assert api.state("b") == ToolState.REMOVED


def test_register_all_emits_for_each():
    api = ToolAPI()

    seen = []

    api.on(ToolEvent.REGISTERED, seen.append)

    api.register_all([make_tool("a"), make_tool("b")])

    assert len(seen) == 2


def test_a_disabled_tool_registers_as_disabled():
    api = ToolAPI()

    tool = make_tool()
    tool.disable()

    api.register(tool)

    assert api.state("read_file") == ToolState.DISABLED


# ============================================================
# v0.8.11 LIST / INSPECT / EXECUTE
# ============================================================


def test_list_and_names():
    api = ToolAPI()

    api.register_all([make_tool("zebra"), make_tool("alpha")])

    assert api.count() == 2
    assert api.names() == ["alpha", "zebra"]


def test_inspect_returns_the_tool_description():
    api = ToolAPI()

    api.register(make_tool())

    data = api.inspect("read_file")

    assert data["name"] == "read_file"
    assert data["enabled"] is True
    assert data["metadata"]["category"] == "filesystem"


def test_inspect_unknown_tool():
    assert ToolAPI().inspect("nope") is None


def test_execute_emits_executed():
    api = ToolAPI()

    seen = []

    api.on(ToolEvent.EXECUTED, seen.append)

    api.create("add", "Add.", lambda a, b: a + b)

    api.execute("add", 1, 2)

    assert len(seen) == 1
    assert seen[0]["success"] is True


def test_failed_execution_emits_failed():
    api = ToolAPI()

    seen = []

    api.on(ToolEvent.FAILED, seen.append)

    api.create("explode", "Fails.", lambda: 1 / 0)

    api.execute("explode")

    assert len(seen) == 1
    assert seen[0]["success"] is False
    assert "ZeroDivisionError" in seen[0]["error"]


def test_history_through_the_api():
    api = ToolAPI()

    api.create("add", "Add.", lambda a, b: a + b)
    api.execute("add", 1, 2)
    api.remove("add")

    events = [record["event"] for record in api.history(name="add")]

    assert ToolEvent.REGISTERED in events
    assert ToolEvent.EXECUTED in events
    assert ToolEvent.REMOVED in events


def test_api_adopts_a_prepopulated_registry():
    from riya.tools import ToolRegistry

    registry = ToolRegistry()
    registry.register(make_tool())

    api = ToolAPI(registry=registry)

    assert api.state("read_file") == ToolState.ENABLED
