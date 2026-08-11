import time

from riya.tools.definition import Tool
from riya.tools.executor import ToolExecutor
from riya.tools.registry import ToolRegistry
from riya.tools.result import ToolResult


def make_executor(handler, timeout=None):
    registry = ToolRegistry()

    registry.register(
        Tool(
            name="test_tool",
            description="Test tool.",
            handler=handler,
            metadata={"risk": "safe"},
        )
    )

    return ToolExecutor(
        registry,
        timeout=timeout,
    )


# ============================================================
# NO TIMEOUT
# ============================================================

def test_no_timeout_allows_normal_execution():
    def handler():
        return "ok"

    executor = make_executor(handler)

    result = executor.execute(
        "test_tool"
    )

    assert result.success
    assert result.value == "ok"


# ============================================================
# TIMEOUT VALIDATION
# ============================================================

def test_none_timeout_is_valid():
    executor = make_executor(
        lambda: "ok",
        timeout=None,
    )

    assert executor.timeout is None


def test_timeout_is_stored_as_float():
    executor = make_executor(
        lambda: "ok",
        timeout=1,
    )

    assert executor.timeout == 1.0


def test_zero_timeout_fails():
    try:
        make_executor(
            lambda: "ok",
            timeout=0,
        )
        assert False
    except ValueError:
        assert True


def test_negative_timeout_fails():
    try:
        make_executor(
            lambda: "ok",
            timeout=-1,
        )
        assert False
    except ValueError:
        assert True


def test_string_timeout_fails():
    try:
        make_executor(
            lambda: "ok",
            timeout="1",
        )
        assert False
    except ValueError:
        assert True


def test_boolean_timeout_fails():
    try:
        make_executor(
            lambda: "ok",
            timeout=True,
        )
        assert False
    except ValueError:
        assert True


# ============================================================
# NORMAL EXECUTION WITH TIMEOUT
# ============================================================

def test_fast_tool_finishes_before_timeout():
    def handler():
        return "finished"

    executor = make_executor(
        handler,
        timeout=1,
    )

    result = executor.execute(
        "test_tool"
    )

    assert result.success
    assert result.value == "finished"


def test_timeout_does_not_affect_fast_tool():
    def handler():
        return 42

    executor = make_executor(
        handler,
        timeout=0.5,
    )

    result = executor.execute(
        "test_tool"
    )

    assert result.success
    assert result.value == 42


# ============================================================
# TIMEOUT FAILURE
# ============================================================

def test_slow_tool_times_out():
    def handler():
        time.sleep(0.5)
        return "finished"

    executor = make_executor(
        handler,
        timeout=0.05,
    )

    result = executor.execute(
        "test_tool"
    )

    assert isinstance(
        result,
        ToolResult,
    )

    assert not result.success
    assert "TimeoutError" in result.error
    assert "timed out" in result.error


def test_timeout_result_contains_tool_name():
    def handler():
        time.sleep(0.5)

    executor = make_executor(
        handler,
        timeout=0.05,
    )

    result = executor.execute(
        "test_tool"
    )

    assert not result.success
    assert result.tool == "test_tool"


def test_timeout_result_has_duration():
    def handler():
        time.sleep(0.5)

    executor = make_executor(
        handler,
        timeout=0.05,
    )

    result = executor.execute(
        "test_tool"
    )

    assert not result.success
    assert result.duration is not None
    assert result.duration >= 0.04


# ============================================================
# TIMEOUT DOES NOT CRASH EXECUTOR
# ============================================================

def test_executor_survives_timeout():
    calls = []

    def handler():
        calls.append("called")

        if len(calls) == 1:
            time.sleep(0.5)
            return "slow"

        return "fast"

    executor = make_executor(
        handler,
        timeout=0.05,
    )

    first = executor.execute(
        "test_tool"
    )

    assert not first.success

    second = executor.execute(
        "test_tool"
    )

    assert second.success
    assert second.value == "fast"


# ============================================================
# TIMEOUT COUNTS AS EXECUTION
# ============================================================

def test_timeout_consumes_execution_call():
    def handler():
        time.sleep(0.5)

    executor = ToolExecutor(
        ToolRegistry()
    )

    registry = executor.registry

    registry.register(
        Tool(
            name="slow",
            description="Slow tool.",
            handler=handler,
            metadata={"risk": "safe"},
        )
    )

    executor.timeout = 0.05
    executor.max_calls = 1

    first = executor.execute(
        "slow"
    )

    assert not first.success
    assert executor.calls == 1

    second = executor.execute(
        "slow"
    )

    assert not second.success
    assert "limit" in second.error.lower()

    assert executor.calls == 1


# ============================================================
# HANDLER ERRORS WITH TIMEOUT
# ============================================================

def test_handler_error_before_timeout():
    def handler():
        raise RuntimeError("boom")

    executor = make_executor(
        handler,
        timeout=1,
    )

    result = executor.execute(
        "test_tool"
    )

    assert not result.success
    assert "RuntimeError" in result.error
    assert "boom" in result.error


def test_handler_error_does_not_become_timeout():
    def handler():
        raise ValueError("bad")

    executor = make_executor(
        handler,
        timeout=1,
    )

    result = executor.execute(
        "test_tool"
    )

    assert not result.success
    assert "ValueError" in result.error
    assert "TimeoutError" not in result.error


# ============================================================
# ARGUMENTS WITH TIMEOUT
# ============================================================

def test_timeout_execution_passes_arguments():
    def handler(value):
        return value * 2

    executor = make_executor(
        handler,
        timeout=1,
    )

    result = executor.execute(
        "test_tool",
        5,
    )

    assert result.success
    assert result.value == 10


def test_timeout_execution_passes_keyword_arguments():
    def handler(value):
        return value * 2

    executor = make_executor(
        handler,
        timeout=1,
    )

    result = executor.execute(
        "test_tool",
        value=5,
    )

    assert result.success
    assert result.value == 10


# ============================================================
# TOOL RESULT WITH TIMEOUT
# ============================================================

def test_tool_result_is_preserved_with_timeout():
    def handler():
        return ToolResult.ok(
            "already wrapped"
        )

    executor = make_executor(
        handler,
        timeout=1,
    )

    result = executor.execute(
        "test_tool"
    )

    assert result.success
    assert result.value == "already wrapped"
    assert result.tool == "test_tool"


# ============================================================
# TIMEOUT IS PER EXECUTOR
# ============================================================

def test_timeout_is_per_executor():
    def slow():
        time.sleep(0.2)
        return "done"

    fast_executor = make_executor(
        slow,
        timeout=1,
    )

    strict_executor = make_executor(
        slow,
        timeout=0.01,
    )

    fast = fast_executor.execute(
        "test_tool"
    )

    strict = strict_executor.execute(
        "test_tool"
    )

    assert fast.success
    assert not strict.success
    assert "TimeoutError" in strict.error