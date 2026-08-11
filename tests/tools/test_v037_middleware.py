import pytest

from riya.tools.middleware import (
    MiddlewareContext,
    MiddlewareManager,
    ToolMiddleware,
)


def test_middleware_context():
    context = MiddlewareContext(
        tool="echo",
        arguments={"value": "hello"},
    )

    assert context.tool == "echo"
    assert context.arguments == {
        "value": "hello"
    }
    assert context.result is None
    assert context.error is None
    assert context.state == {}


def test_middleware_creation():
    middleware = ToolMiddleware()

    assert middleware.before is None
    assert middleware.after is None
    assert middleware.error is None


def test_middleware_rejects_invalid_before():
    with pytest.raises(TypeError):
        ToolMiddleware(before="invalid")


def test_middleware_rejects_invalid_after():
    with pytest.raises(TypeError):
        ToolMiddleware(after="invalid")


def test_middleware_rejects_invalid_error():
    with pytest.raises(TypeError):
        ToolMiddleware(error="invalid")


def test_manager_starts_empty():
    manager = MiddlewareManager()

    assert manager.count() == 0


def test_global_middleware():
    manager = MiddlewareManager()

    middleware = ToolMiddleware()

    manager.add(middleware)

    assert manager.count() == 1
    assert manager.get("echo") == [middleware]


def test_tool_middleware():
    manager = MiddlewareManager()

    middleware = ToolMiddleware()

    manager.add_for(
        "echo",
        middleware,
    )

    assert manager.count() == 1
    assert manager.get("echo") == [middleware]


def test_global_and_tool_middleware_order():
    manager = MiddlewareManager()

    first = ToolMiddleware()
    second = ToolMiddleware()

    manager.add(first)
    manager.add_for(
        "echo",
        second,
    )

    assert manager.get("echo") == [
        first,
        second,
    ]


def test_middleware_executes():
    manager = MiddlewareManager()

    calls = []

    middleware = ToolMiddleware(
        before=lambda context:
            calls.append("before"),
        after=lambda context:
            calls.append("after"),
    )

    manager.add(middleware)

    context = manager.execute(
        "echo",
        {"value": "hello"},
        lambda value: value.upper(),
    )

    assert calls == [
        "before",
        "after",
    ]

    assert context.result == "HELLO"


def test_middleware_can_modify_arguments():
    manager = MiddlewareManager()

    def before(context):
        context.arguments["value"] = "changed"

    manager.add(
        ToolMiddleware(
            before=before,
        )
    )

    context = manager.execute(
        "echo",
        {"value": "original"},
        lambda value: value,
    )

    assert context.result == "changed"


def test_middleware_can_store_state():
    manager = MiddlewareManager()

    def before(context):
        context.state["started"] = True

    manager.add(
        ToolMiddleware(
            before=before,
        )
    )

    context = manager.execute(
        "echo",
        {},
        lambda: "done",
    )

    assert context.state["started"] is True


def test_middleware_error():
    manager = MiddlewareManager()

    errors = []

    def on_error(context):
        errors.append(context.error)

    manager.add(
        ToolMiddleware(
            error=on_error,
        )
    )

    with pytest.raises(RuntimeError):
        manager.execute(
            "echo",
            {},
            lambda: (_ for _ in ()).throw(
                RuntimeError("boom")
            ),
        )

    assert len(errors) == 1
    assert isinstance(
        errors[0],
        RuntimeError,
    )


def test_middleware_remove():
    manager = MiddlewareManager()

    middleware = ToolMiddleware()

    manager.add(middleware)

    assert manager.count() == 1

    manager.remove(middleware)

    assert manager.count() == 0


def test_middleware_remove_for_tool():
    manager = MiddlewareManager()

    middleware = ToolMiddleware()

    manager.add_for(
        "echo",
        middleware,
    )

    manager.remove_for(
        "echo",
        middleware,
    )

    assert manager.get("echo") == []


def test_middleware_clear():
    manager = MiddlewareManager()

    manager.add(ToolMiddleware())
    manager.add_for(
        "echo",
        ToolMiddleware(),
    )

    manager.clear()

    assert manager.count() == 0


def test_middleware_clear_for():
    manager = MiddlewareManager()

    manager.add_for(
        "echo",
        ToolMiddleware(),
    )

    manager.add_for(
        "pwd",
        ToolMiddleware(),
    )

    manager.clear_for("echo")

    assert manager.get("echo") == []
    assert len(manager.get("pwd")) == 1


def test_manager_rejects_invalid_tool():
    manager = MiddlewareManager()

    with pytest.raises(TypeError):
        manager.add_for(
            123,
            ToolMiddleware(),
        )


def test_manager_rejects_empty_tool():
    manager = MiddlewareManager()

    with pytest.raises(ValueError):
        manager.add_for(
            "",
            ToolMiddleware(),
        )


def test_manager_rejects_invalid_middleware():
    manager = MiddlewareManager()

    with pytest.raises(TypeError):
        manager.add("invalid")


def test_manager_execute_rejects_invalid_arguments():
    manager = MiddlewareManager()

    with pytest.raises(TypeError):
        manager.execute(
            "echo",
            [],
            lambda: None,
        )


def test_manager_execute_rejects_invalid_handler():
    manager = MiddlewareManager()

    with pytest.raises(TypeError):
        manager.execute(
            "echo",
            {},
            "invalid",
        )