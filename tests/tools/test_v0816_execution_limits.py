from riya.tools.definition import Tool
from riya.tools.executor import ToolExecutor
from riya.tools.registry import ToolRegistry


def make_tool(name="test_tool"):
    return Tool(
        name=name,
        description="A test tool.",
        handler=lambda: "ok",
        metadata={"risk": "safe"},
    )


def make_executor(max_calls=None):
    registry = ToolRegistry()
    registry.register(make_tool())

    return ToolExecutor(
        registry,
        max_calls=max_calls,
    )


# ============================================================
# NO LIMIT
# ============================================================

def test_no_execution_limit():
    executor = make_executor()

    for _ in range(10):
        result = executor.execute("test_tool")
        assert result.success

    assert executor.calls == 10


# ============================================================
# LIMIT
# ============================================================

def test_execution_limit():
    executor = make_executor(
        max_calls=2
    )

    first = executor.execute(
        "test_tool"
    )

    second = executor.execute(
        "test_tool"
    )

    third = executor.execute(
        "test_tool"
    )

    assert first.success
    assert second.success

    assert not third.success
    assert "limit" in third.error.lower()

    assert executor.calls == 2


def test_zero_execution_limit():
    executor = make_executor(
        max_calls=0
    )

    result = executor.execute(
        "test_tool"
    )

    assert not result.success
    assert "limit" in result.error.lower()

    assert executor.calls == 0


def test_limit_is_per_executor():
    first = make_executor(
        max_calls=1
    )

    second = make_executor(
        max_calls=1
    )

    assert first.execute(
        "test_tool"
    ).success

    assert second.execute(
        "test_tool"
    ).success


# ============================================================
# COUNTER
# ============================================================

def test_execution_counter_increments():
    executor = make_executor()

    assert executor.calls == 0

    executor.execute(
        "test_tool"
    )

    assert executor.calls == 1

    executor.execute(
        "test_tool"
    )

    assert executor.calls == 2


def test_failed_handler_still_counts_as_call():
    registry = ToolRegistry()

    def failing():
        raise RuntimeError("boom")

    registry.register(
        Tool(
            name="failing",
            description="Fails.",
            handler=failing,
            metadata={"risk": "safe"},
        )
    )

    executor = ToolExecutor(
        registry,
        max_calls=1,
    )

    result = executor.execute(
        "failing"
    )

    assert not result.success
    assert executor.calls == 1

    second = executor.execute(
        "failing"
    )

    assert not second.success
    assert "limit" in second.error.lower()

    assert executor.calls == 1


# ============================================================
# FAILED / DENIED CALLS DO NOT CONSUME LIMIT
# ============================================================

def test_missing_tool_does_not_consume_limit():
    executor = make_executor(
        max_calls=1
    )

    result = executor.execute(
        "missing_tool"
    )

    assert not result.success
    assert executor.calls == 0

    valid = executor.execute(
        "test_tool"
    )

    assert valid.success
    assert executor.calls == 1


def test_disabled_tool_does_not_consume_limit():
    registry = ToolRegistry()

    tool = make_tool()

    tool.disable()

    registry.register(tool)

    executor = ToolExecutor(
        registry,
        max_calls=1,
    )

    result = executor.execute(
        "test_tool"
    )

    assert not result.success
    assert executor.calls == 0


# ============================================================
# RESET
# ============================================================

def test_reset_calls():
    executor = make_executor(
        max_calls=2
    )

    executor.execute(
        "test_tool"
    )

    executor.execute(
        "test_tool"
    )

    assert executor.calls == 2

    previous = executor.reset_calls()

    assert previous == 2
    assert executor.calls == 0


def test_reset_allows_execution_again():
    executor = make_executor(
        max_calls=1
    )

    assert executor.execute(
        "test_tool"
    ).success

    assert not executor.execute(
        "test_tool"
    ).success

    executor.reset_calls()

    result = executor.execute(
        "test_tool"
    )

    assert result.success
    assert executor.calls == 1


def test_reset_empty_counter():
    executor = make_executor(
        max_calls=5
    )

    assert executor.reset_calls() == 0
    assert executor.calls == 0


# ============================================================
# VALIDATION
# ============================================================

def test_negative_max_calls_fails():
    try:
        make_executor(
            max_calls=-1
        )
        assert False
    except ValueError:
        assert True


def test_non_integer_max_calls_fails():
    try:
        make_executor(
            max_calls="10"
        )
        assert False
    except ValueError:
        assert True


def test_float_max_calls_fails():
    try:
        make_executor(
            max_calls=2.5
        )
        assert False
    except ValueError:
        assert True


def test_boolean_max_calls_fails():
    try:
        make_executor(
            max_calls=True
        )
        assert False
    except ValueError:
        assert True


def test_none_max_calls_is_valid():
    executor = make_executor(
        max_calls=None
    )

    assert executor.max_calls is None