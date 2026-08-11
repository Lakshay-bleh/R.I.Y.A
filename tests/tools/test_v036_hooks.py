import pytest

from riya.tools.hooks import (
    ToolHookManager,
    ToolHooks,
)


def test_hooks_start_empty():
    hooks = ToolHooks()

    assert hooks.before == []
    assert hooks.after == []
    assert hooks.error == []


def test_add_before_hook():
    hooks = ToolHooks()

    def before(tool, arguments):
        pass

    assert hooks.add_before(before) is hooks
    assert hooks.before == [before]


def test_add_after_hook():
    hooks = ToolHooks()

    def after(tool, arguments, result):
        pass

    hooks.add_after(after)

    assert hooks.after == [after]


def test_add_error_hook():
    hooks = ToolHooks()

    def error(tool, arguments, exception):
        pass

    hooks.add_error(error)

    assert hooks.error == [error]


def test_before_hook_runs():
    hooks = ToolHooks()
    calls = []

    def before(tool, arguments):
        calls.append(
            (tool, arguments)
        )

    hooks.add_before(before)

    arguments = {"value": 10}

    hooks.run_before(
        "test",
        arguments,
    )

    assert calls == [
        ("test", arguments)
    ]


def test_after_hook_runs():
    hooks = ToolHooks()
    calls = []

    def after(tool, arguments, result):
        calls.append(
            (tool, arguments, result)
        )

    hooks.add_after(after)

    hooks.run_after(
        "test",
        {"value": 10},
        "result",
    )

    assert calls == [
        (
            "test",
            {"value": 10},
            "result",
        )
    ]


def test_error_hook_runs():
    hooks = ToolHooks()
    calls = []

    def error(tool, arguments, exception):
        calls.append(
            (tool, arguments, exception)
        )

    hooks.add_error(error)

    exception = RuntimeError("boom")

    hooks.run_error(
        "test",
        {},
        exception,
    )

    assert calls[0][0] == "test"
    assert calls[0][2] is exception


def test_hooks_clear():
    hooks = ToolHooks()

    hooks.add_before(
        lambda *_: None
    )
    hooks.add_after(
        lambda *_: None
    )
    hooks.add_error(
        lambda *_: None
    )

    hooks.clear()

    assert hooks.before == []
    assert hooks.after == []
    assert hooks.error == []


def test_manager_register():
    manager = ToolHookManager()

    hooks = manager.register("echo")

    assert isinstance(
        hooks,
        ToolHooks,
    )

    assert manager.has("echo")


def test_manager_get_missing():
    manager = ToolHookManager()

    hooks = manager.get("missing")

    assert isinstance(
        hooks,
        ToolHooks,
    )


def test_manager_before():
    manager = ToolHookManager()
    calls = []

    manager.before(
        "echo",
        lambda tool, args: calls.append(tool),
    )

    manager.run_before(
        "echo",
        {},
    )

    assert calls == ["echo"]


def test_manager_after():
    manager = ToolHookManager()
    calls = []

    manager.after(
        "echo",
        lambda tool, args, result:
            calls.append(result),
    )

    manager.run_after(
        "echo",
        {},
        "hello",
    )

    assert calls == ["hello"]


def test_manager_error():
    manager = ToolHookManager()
    calls = []

    manager.on_error(
        "echo",
        lambda tool, args, error:
            calls.append(str(error)),
    )

    manager.run_error(
        "echo",
        {},
        RuntimeError("boom"),
    )

    assert calls == ["boom"]


def test_manager_remove():
    manager = ToolHookManager()

    manager.register("echo")

    assert manager.has("echo")

    manager.remove("echo")

    assert not manager.has("echo")


def test_manager_clear():
    manager = ToolHookManager()

    manager.register("one")
    manager.register("two")

    manager.clear()

    assert not manager.has("one")
    assert not manager.has("two")


def test_hook_rejects_non_callable():
    hooks = ToolHooks()

    with pytest.raises(TypeError):
        hooks.add_before("invalid")


def test_manager_rejects_non_string_tool():
    manager = ToolHookManager()

    with pytest.raises(TypeError):
        manager.register(123)


def test_manager_rejects_empty_tool():
    manager = ToolHookManager()

    with pytest.raises(ValueError):
        manager.register("")