import time

import pytest

from riya.tools.definition import Tool
from riya.tools.executor import ToolExecutor
from riya.tools.registry import ToolRegistry


# ============================================================
# Helpers
# ============================================================


def make_tool(
    name="test.tool",
    handler=None,
    enabled=True,
):
    if handler is None:
        handler = lambda: "ok"

    return Tool(
        name=name,
        description=f"Test tool: {name}",
        handler=handler,
        enabled=enabled,
    )


def make_executor(
    tool=None,
    safety=None,
    timeout=None,
    max_calls=None,
):
    registry = ToolRegistry()

    if tool is not None:
        registry.register(tool)

    return ToolExecutor(
        registry,
        safety=safety,
        timeout=timeout,
        max_calls=max_calls,
    )


# ============================================================
# Disabled tools
# ============================================================


def test_disabled_tool_is_rejected():
    tool = make_tool(
        enabled=False,
    )

    executor = make_executor(tool)

    result = executor.execute(
        "test.tool"
    )

    assert result.success is False
    assert "disabled" in result.error.lower()


# ============================================================
# Unknown tools
# ============================================================


def test_unknown_tool_is_rejected():
    executor = make_executor()

    result = executor.execute(
        "does.not.exist"
    )

    assert result.success is False
    assert "not found" in result.error.lower()


# ============================================================
# Exceptions
# ============================================================


def test_tool_exception_does_not_escape():
    def explode():
        raise RuntimeError("boom")

    tool = make_tool(
        handler=explode,
    )

    executor = make_executor(tool)

    result = executor.execute(
        "test.tool"
    )

    assert result.success is False
    assert "RuntimeError" in result.error
    assert "boom" in result.error


def test_type_error_does_not_escape():
    def bad():
        raise TypeError("bad input")

    tool = make_tool(
        handler=bad,
    )

    executor = make_executor(tool)

    result = executor.execute(
        "test.tool"
    )

    assert result.success is False
    assert "TypeError" in result.error


# ============================================================
# Execution limits
# ============================================================


def test_max_calls_blocks_after_limit():
    tool = make_tool()

    executor = make_executor(
        tool,
        max_calls=2,
    )

    first = executor.execute(
        "test.tool"
    )

    second = executor.execute(
        "test.tool"
    )

    third = executor.execute(
        "test.tool"
    )

    assert first.success
    assert second.success
    assert third.success is False
    assert "limit" in third.error.lower()


def test_max_calls_zero_blocks_everything():
    tool = make_tool()

    executor = make_executor(
        tool,
        max_calls=0,
    )

    result = executor.execute(
        "test.tool"
    )

    assert result.success is False
    assert "limit" in result.error.lower()


def test_reset_calls_restores_budget():
    tool = make_tool()

    executor = make_executor(
        tool,
        max_calls=1,
    )

    first = executor.execute(
        "test.tool"
    )

    assert first.success

    blocked = executor.execute(
        "test.tool"
    )

    assert blocked.success is False

    previous = executor.reset_calls()

    assert previous == 1

    allowed = executor.execute(
        "test.tool"
    )

    assert allowed.success


# ============================================================
# Timeout
# ============================================================


def test_timeout_rejects_slow_tool():
    # The tool sleeps far longer than the limit, so the margin is wide enough
    # for a slow CI machine (a 0.15 s ceiling failed once at 0.187 s on macOS).
    def slow():
        time.sleep(2)
        return "finished"

    tool = make_tool(
        handler=slow,
    )

    executor = make_executor(
        tool,
        timeout=0.2,
    )

    started = time.monotonic()

    result = executor.execute(
        "test.tool"
    )

    elapsed = time.monotonic() - started

    assert result.success is False
    assert "timed out" in result.error.lower()
    assert elapsed < 1.5  # returned at the limit, long before the 2 s tool finished


# ============================================================
# Timeout validation
# ============================================================


@pytest.mark.parametrize(
    "value",
    [
        0,
        -1,
        True,
        False,
        "1",
        [],
        {},
    ],
)
def test_invalid_timeout_rejected(value):
    with pytest.raises(ValueError):
        make_executor(
            timeout=value,
        )


def test_none_timeout_is_allowed():
    executor = make_executor(
        timeout=None,
    )

    assert executor.timeout is None


# ============================================================
# max_calls validation
# ============================================================


@pytest.mark.parametrize(
    "value",
    [
        -1,
        True,
        False,
        1.5,
        "10",
        [],
        {},
    ],
)
def test_invalid_max_calls_rejected(value):
    with pytest.raises(ValueError):
        make_executor(
            max_calls=value,
        )


def test_none_max_calls_is_allowed():
    executor = make_executor(
        max_calls=None,
    )

    assert executor.max_calls is None


# ============================================================
# Safety gate
# ============================================================


class DenyAllSafety:
    def check(self, tool):
        return "Tool execution denied."


class AllowSafety:
    def check(self, tool):
        return None


def test_safety_gate_blocks_tool():
    tool = make_tool()

    executor = make_executor(
        tool,
        safety=DenyAllSafety(),
    )

    result = executor.execute(
        "test.tool"
    )

    assert result.success is False
    assert "denied" in result.error.lower()


def test_safety_denial_does_not_consume_call():
    tool = make_tool()

    executor = make_executor(
        tool,
        safety=DenyAllSafety(),
        max_calls=1,
    )

    result = executor.execute(
        "test.tool"
    )

    assert result.success is False
    assert executor.calls == 0


def test_safety_can_allow_tool():
    tool = make_tool()

    executor = make_executor(
        tool,
        safety=AllowSafety(),
    )

    result = executor.execute(
        "test.tool"
    )

    assert result.success


# ============================================================
# ToolResult containment
# ============================================================


def test_normal_value_becomes_success_result():
    tool = make_tool(
        handler=lambda: 42,
    )

    executor = make_executor(tool)

    result = executor.execute(
        "test.tool"
    )

    assert result.success
    assert result.value == 42
    assert result.tool == "test.tool"


# ============================================================
# Argument failures
# ============================================================


def test_bad_arguments_become_failed_result():
    def requires_argument(value):
        return value

    tool = make_tool(
        handler=requires_argument,
    )

    executor = make_executor(tool)

    result = executor.execute(
        "test.tool"
    )

    assert result.success is False
    assert "TypeError" in result.error


# ============================================================
# execute_all safety
# ============================================================


def test_execute_all_does_not_stop_after_failure():
    good = make_tool(
        name="good",
    )

    bad = make_tool(
        name="bad",
        handler=lambda: (_ for _ in ()).throw(
            RuntimeError("failure")
        ),
    )

    registry = ToolRegistry()
    registry.register(good)
    registry.register(bad)

    executor = ToolExecutor(
        registry
    )

    results = executor.execute_all(
        [
            "bad",
            "good",
        ]
    )

    assert len(results) == 2
    assert results[0].success is False
    assert results[1].success is True


# ============================================================
# Parallel execution safety
# ============================================================


def test_parallel_execution_preserves_all_results():
    good = make_tool(
        name="good",
    )

    bad = make_tool(
        name="bad",
        handler=lambda: (_ for _ in ()).throw(
            RuntimeError("failure")
        ),
    )

    registry = ToolRegistry()
    registry.register(good)
    registry.register(bad)

    executor = ToolExecutor(
        registry
    )

    results = executor.execute_parallel(
        [
            "good",
            "bad",
            "good",
        ],
        max_workers=3,
    )

    assert len(results) == 3
    assert results[0].success is True
    assert results[1].success is False
    assert results[2].success is True


# ============================================================
# Parallel invalid worker count
# ============================================================


@pytest.mark.parametrize(
    "workers",
    [
        0,
        -1,
        True,
        False,
        "3",
        1.5,
    ],
)
def test_parallel_rejects_invalid_worker_count(
    workers,
):
    tool = make_tool()

    registry = ToolRegistry()
    registry.register(tool)

    executor = ToolExecutor(
        registry
    )

    with pytest.raises(ValueError):
        executor.execute_parallel(
            ["test.tool"],
            max_workers=workers,
        )


# ============================================================
# Empty parallel execution
# ============================================================


def test_parallel_empty_input():
    executor = make_executor()

    result = executor.execute_parallel(
        [],
    )

    assert result == []