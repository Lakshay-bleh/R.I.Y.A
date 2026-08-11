from riya.tools.definition import Tool
from riya.tools.executor import ToolExecutor
from riya.tools.registry import ToolRegistry
from riya.tools.result import ToolResult


def make_executor(handler, name="test_tool"):
    registry = ToolRegistry()

    registry.register(
        Tool(
            name=name,
            description="Test tool.",
            handler=handler,
            metadata={"risk": "safe"},
        )
    )

    return ToolExecutor(registry)


# ============================================================
# HANDLER ERRORS
# ============================================================

def test_handler_exception_becomes_failed_result():
    def handler():
        raise RuntimeError("boom")

    executor = make_executor(handler)

    result = executor.execute(
        "test_tool"
    )

    assert isinstance(result, ToolResult)
    assert not result.success
    assert "RuntimeError" in result.error
    assert "boom" in result.error


def test_value_error_becomes_failed_result():
    def handler():
        raise ValueError("bad value")

    executor = make_executor(handler)

    result = executor.execute(
        "test_tool"
    )

    assert not result.success
    assert "ValueError" in result.error
    assert "bad value" in result.error


def test_type_error_becomes_failed_result():
    def handler():
        raise TypeError("wrong type")

    executor = make_executor(handler)

    result = executor.execute(
        "test_tool"
    )

    assert not result.success
    assert "TypeError" in result.error


def test_key_error_becomes_failed_result():
    def handler():
        raise KeyError("missing")

    executor = make_executor(handler)

    result = executor.execute(
        "test_tool"
    )

    assert not result.success
    assert "KeyError" in result.error


def test_exception_does_not_escape_executor():
    def handler():
        raise Exception("should be isolated")

    executor = make_executor(handler)

    try:
        result = executor.execute(
            "test_tool"
        )
    except Exception:
        assert False

    assert not result.success


# ============================================================
# BAD ARGUMENTS
# ============================================================

def test_missing_required_argument_becomes_failed_result():
    def handler(value):
        return value

    executor = make_executor(handler)

    result = executor.execute(
        "test_tool"
    )

    assert not result.success
    assert "TypeError" in result.error


def test_unexpected_argument_becomes_failed_result():
    def handler():
        return "ok"

    executor = make_executor(handler)

    result = executor.execute(
        "test_tool",
        unexpected="value",
    )

    assert not result.success
    assert "TypeError" in result.error


def test_wrong_argument_type_from_handler_isolated():
    def handler(value):
        return value.upper()

    executor = make_executor(handler)

    result = executor.execute(
        "test_tool",
        123,
    )

    assert not result.success
    assert "AttributeError" in result.error


# ============================================================
# SUCCESS IS STILL NORMAL
# ============================================================

def test_successful_handler_returns_successful_result():
    def handler():
        return "hello"

    executor = make_executor(handler)

    result = executor.execute(
        "test_tool"
    )

    assert result.success
    assert result.value == "hello"


def test_handler_receives_positional_arguments():
    def handler(a, b):
        return a + b

    executor = make_executor(handler)

    result = executor.execute(
        "test_tool",
        2,
        3,
    )

    assert result.success
    assert result.value == 5

def test_handler_receives_keyword_arguments():
    def handler(greeting):
        return f"Hello {greeting}"

    executor = make_executor(handler)

    result = executor.execute(
        "test_tool",
        greeting="RIYA",
    )

    assert result.success
    assert result.value == "Hello RIYA"

# ============================================================
# TOOL RESULT PASSTHROUGH
# ============================================================

def test_handler_can_return_tool_result():
    def handler():
        return ToolResult.ok(
            "already wrapped"
        )

    executor = make_executor(handler)

    result = executor.execute(
        "test_tool"
    )

    assert result.success
    assert result.value == "already wrapped"


def test_failed_tool_result_is_preserved():
    def handler():
        return ToolResult.failure(
            "handler failure"
        )

    executor = make_executor(handler)

    result = executor.execute(
        "test_tool"
    )

    assert not result.success
    assert result.error == "handler failure"


def test_tool_result_gets_tool_name():
    def handler():
        return ToolResult.ok(
            "value"
        )

    executor = make_executor(handler)

    result = executor.execute(
        "test_tool"
    )

    assert result.tool == "test_tool"


def test_tool_result_gets_duration():
    def handler():
        return ToolResult.ok(
            "value"
        )

    executor = make_executor(handler)

    result = executor.execute(
        "test_tool"
    )

    assert result.duration is not None
    assert result.duration >= 0


# ============================================================
# EXECUTOR REMAINS USABLE AFTER FAILURE
# ============================================================

def test_executor_can_continue_after_failure():
    state = {
        "calls": 0
    }

    def handler():
        state["calls"] += 1

        if state["calls"] == 1:
            raise RuntimeError("first call")

        return "second call"

    executor = make_executor(handler)

    first = executor.execute(
        "test_tool"
    )

    second = executor.execute(
        "test_tool"
    )

    assert not first.success
    assert second.success
    assert second.value == "second call"


def test_failure_does_not_break_other_tools():
    registry = ToolRegistry()

    def failing():
        raise RuntimeError("broken")

    def working():
        return "working"

    registry.register(
        Tool(
            name="failing",
            description="Fails.",
            handler=failing,
            metadata={"risk": "safe"},
        )
    )

    registry.register(
        Tool(
            name="working",
            description="Works.",
            handler=working,
            metadata={"risk": "safe"},
        )
    )

    executor = ToolExecutor(
        registry
    )

    failed = executor.execute(
        "failing"
    )

    succeeded = executor.execute(
        "working"
    )

    assert not failed.success
    assert succeeded.success
    assert succeeded.value == "working"


# ============================================================
# MISSING TOOL
# ============================================================

def test_missing_tool_isolated():
    executor = make_executor(
        lambda: "ok"
    )

    result = executor.execute(
        "does_not_exist"
    )

    assert not result.success
    assert "not found" in result.error.lower()


# ============================================================
# DISABLED TOOL
# ============================================================

def test_disabled_tool_isolated():
    tool = Tool(
        name="test_tool",
        description="Disabled tool.",
        handler=lambda: "ok",
        metadata={"risk": "safe"},
    )

    tool.disable()

    registry = ToolRegistry()
    registry.register(tool)

    executor = ToolExecutor(
        registry
    )

    result = executor.execute(
        "test_tool"
    )

    assert not result.success
    assert "disabled" in result.error.lower()


# ============================================================
# BATCH ISOLATION
# ============================================================

def test_batch_continues_after_failure():
    def failing():
        raise RuntimeError("broken")

    def working():
        return "ok"

    registry = ToolRegistry()

    registry.register(
        Tool(
            name="failing",
            description="Fails.",
            handler=failing,
            metadata={"risk": "safe"},
        )
    )

    registry.register(
        Tool(
            name="working",
            description="Works.",
            handler=working,
            metadata={"risk": "safe"},
        )
    )

    executor = ToolExecutor(
        registry
    )

    results = executor.execute_all(
        [
            "failing",
            "working",
        ]
    )

    assert len(results) == 2

    assert not results[0].success
    assert results[1].success
    assert results[1].value == "ok"


def test_batch_failure_does_not_stop_later_calls():
    calls = []

    def first():
        calls.append("first")
        raise RuntimeError("failed")

    def second():
        calls.append("second")
        return "second"

    registry = ToolRegistry()

    registry.register(
        Tool(
            name="first",
            description="First.",
            handler=first,
            metadata={"risk": "safe"},
        )
    )

    registry.register(
        Tool(
            name="second",
            description="Second.",
            handler=second,
            metadata={"risk": "safe"},
        )
    )

    executor = ToolExecutor(
        registry
    )

    results = executor.execute_all(
        [
            "first",
            "second",
        ]
    )

    assert calls == [
        "first",
        "second",
    ]

    assert not results[0].success
    assert results[1].success