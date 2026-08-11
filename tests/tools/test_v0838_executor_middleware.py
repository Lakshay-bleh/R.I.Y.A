from riya.tools.definition import Tool
from riya.tools.executor import ToolExecutor
from riya.tools.middleware import (
    MiddlewareManager,
    ToolMiddleware,
)
from riya.tools.registry import ToolRegistry


def make_executor(handler):
    registry = ToolRegistry()

    registry.register(
        Tool(
            name="test",
            description="Test tool",
            handler=handler,
        )
    )

    middleware = MiddlewareManager()

    return ToolExecutor(
        registry,
        middleware=middleware,
    ), middleware


def test_executor_accepts_middleware():
    executor, middleware = make_executor(
        lambda: "ok"
    )

    assert executor.middleware is middleware


def test_middleware_runs_before_and_after():
    calls = []

    executor, middleware = make_executor(
        lambda: "done"
    )

    middleware.add(
        ToolMiddleware(
            before=lambda context:
                calls.append("before"),
            after=lambda context:
                calls.append("after"),
        )
    )

    result = executor.execute("test")

    assert result.success
    assert result.value == "done"

    assert calls == [
        "before",
        "after",
    ]


def test_middleware_can_modify_arguments():
    executor, middleware = make_executor(
        lambda value: value
    )

    def before(context):
        context.arguments["value"] = "changed"

    middleware.add(
        ToolMiddleware(
            before=before,
        )
    )

    result = executor.execute(
        "test",
        value="original",
    )

    assert result.success
    assert result.value == "changed"


def test_per_tool_middleware_runs():
    calls = []

    executor, middleware = make_executor(
        lambda: "ok"
    )

    middleware.add_for(
        "test",
        ToolMiddleware(
            before=lambda context:
                calls.append("tool-before"),
        ),
    )

    result = executor.execute("test")

    assert result.success
    assert calls == [
        "tool-before"
    ]


def test_middleware_error_becomes_tool_result():
    executor, middleware = make_executor(
        lambda: "ok"
    )

    middleware.add(
        ToolMiddleware(
            before=lambda context:
                (_ for _ in ()).throw(
                    RuntimeError("middleware boom")
                )
        )
    )

    result = executor.execute("test")

    assert not result.success
    assert "middleware boom" in result.error


def test_handler_error_still_becomes_tool_result():
    executor, middleware = make_executor(
        lambda: (_ for _ in ()).throw(
            RuntimeError("handler boom")
        )
    )

    result = executor.execute("test")

    assert not result.success
    assert "handler boom" in result.error


def test_executor_without_middleware_still_works():
    registry = ToolRegistry()

    registry.register(
        Tool(
            name="test",
            description="Test tool",
            handler=lambda: "ok",
        )
    )

    executor = ToolExecutor(registry)

    result = executor.execute("test")

    assert result.success
    assert result.value == "ok"


def test_execute_all_still_works_with_middleware():
    registry = ToolRegistry()

    registry.register(
        Tool(
            name="test",
            description="Test tool",
            handler=lambda value: value,
        )
    )

    middleware = MiddlewareManager()

    calls = []

    middleware.add(
        ToolMiddleware(
            before=lambda context:
                calls.append(context.tool)
        )
    )

    executor = ToolExecutor(
        registry,
        middleware=middleware,
    )

    results = executor.execute_all(
        [
            (
                "test",
                (),
                {"value": "one"},
            ),
            (
                "test",
                (),
                {"value": "two"},
            ),
        ]
    )

    assert len(results) == 2
    assert results[0].value == "one"
    assert results[1].value == "two"

    assert calls == [
        "test",
        "test",
    ]