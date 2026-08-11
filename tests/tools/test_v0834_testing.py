import pytest

from riya.tools.testing import (
    FakeToolExecutor,
    FakeToolResult,
    ToolCall,
    assert_tool_called,
    assert_tool_not_called,
    failed_result,
    successful_result,
)


def test_fake_executor_starts_empty():
    executor = FakeToolExecutor()

    assert executor.calls == []
    assert executor.call_count() == 0


def test_register_handler():
    executor = FakeToolExecutor()

    executor.register(
        "echo",
        lambda text: text,
    )

    assert "echo" in executor.handlers


def test_execute_handler():
    executor = FakeToolExecutor()

    executor.register(
        "echo",
        lambda text: text,
    )

    result = executor.execute(
        "echo",
        text="hello",
    )

    assert result == "hello"


def test_execute_records_call():
    executor = FakeToolExecutor()

    executor.register(
        "echo",
        lambda text: text,
    )

    executor.execute(
        "echo",
        text="hello",
    )

    assert len(executor.calls) == 1

    call = executor.calls[0]

    assert isinstance(
        call,
        ToolCall,
    )

    assert call.name == "echo"
    assert call.arguments == {
        "text": "hello",
    }


def test_called():
    executor = FakeToolExecutor()

    executor.register(
        "echo",
        lambda: "ok",
    )

    executor.execute("echo")

    assert executor.called("echo")
    assert not executor.called("missing")


def test_call_count():
    executor = FakeToolExecutor()

    executor.register(
        "echo",
        lambda: "ok",
    )

    executor.execute("echo")
    executor.execute("echo")

    assert executor.call_count("echo") == 2
    assert executor.call_count("missing") == 0
    assert executor.call_count() == 2


def test_last_call():
    executor = FakeToolExecutor()

    executor.register(
        "echo",
        lambda text: text,
    )

    executor.execute(
        "echo",
        text="first",
    )

    executor.execute(
        "echo",
        text="second",
    )

    assert executor.last_call().arguments == {
        "text": "second",
    }


def test_reset():
    executor = FakeToolExecutor()

    executor.register(
        "echo",
        lambda: "ok",
    )

    executor.execute("echo")

    executor.reset()

    assert executor.calls == []


def test_register_rejects_empty_name():
    executor = FakeToolExecutor()

    with pytest.raises(ValueError):
        executor.register(
            "",
            lambda: None,
        )


def test_register_rejects_non_callable():
    executor = FakeToolExecutor()

    with pytest.raises(TypeError):
        executor.register(
            "echo",
            "not callable",
        )


def test_execute_missing_tool():
    executor = FakeToolExecutor()

    with pytest.raises(KeyError):
        executor.execute("missing")


def test_successful_result():
    result = successful_result("hello")

    assert isinstance(
        result,
        FakeToolResult,
    )

    assert result.success is True
    assert result.value == "hello"
    assert bool(result) is True


def test_failed_result():
    result = failed_result("boom")

    assert result.success is False
    assert result.error == "boom"
    assert bool(result) is False


def test_assert_tool_called():
    executor = FakeToolExecutor()

    executor.register(
        "echo",
        lambda: "ok",
    )

    executor.execute("echo")

    assert_tool_called(
        executor,
        "echo",
    )


def test_assert_tool_not_called():
    executor = FakeToolExecutor()

    assert_tool_not_called(
        executor,
        "echo",
    )


def test_multiple_tools():
    executor = FakeToolExecutor()

    executor.register(
        "first",
        lambda: "one",
    )

    executor.register(
        "second",
        lambda: "two",
    )

    assert executor.execute("first") == "one"
    assert executor.execute("second") == "two"

    assert executor.call_count("first") == 1
    assert executor.call_count("second") == 1