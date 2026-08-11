from riya.tools.api import ToolAPI
from riya.tools.registry import ToolRegistry
from riya.tools.executor import ToolExecutor
from riya.tools.definition import Tool
from riya.tools.result import ToolResult


def test_tool_stack_integrates():
    registry = ToolRegistry()

    tool = Tool(
        name="integration.test",
        description="Integration test tool.",
        handler=lambda value: value * 2,
    )

    registry.register(tool)

    api = ToolAPI()
    api.register_all(
        registry.list()
    )

    executor = ToolExecutor(api.registry)

    result = executor.execute(
        "integration.test",
        21,
    )

    assert result.success
    assert result.value == 42


def test_tool_api_and_executor_share_registry():
    registry = ToolRegistry()

    registry.register(
        Tool(
            name="integration.echo",
            description="Echo integration value.",
            handler=lambda value: value,
        )
    )

    api = ToolAPI()
    api.register_all(
        registry.list()
    )

    executor = ToolExecutor(api.registry)

    result = executor.execute(
        "integration.echo",
        "RIYA",
    )

    assert result.success
    assert result.value == "RIYA"


def test_failed_tool_does_not_escape_executor():
    registry = ToolRegistry()

    def broken():
        raise RuntimeError("integration failure")

    registry.register(
        Tool(
            name="integration.broken",
            description="Broken integration tool.",
            handler=broken,
        )
    )

    executor = ToolExecutor(registry)

    result = executor.execute(
        "integration.broken"
    )

    assert not result.success
    assert "RuntimeError" in result.error


def test_missing_tool_returns_result():
    registry = ToolRegistry()

    executor = ToolExecutor(registry)

    result = executor.execute(
        "integration.missing"
    )

    assert not result.success
    assert "not found" in result.error.lower()


def test_tool_result_survives_integration():
    registry = ToolRegistry()

    def handler():
        return ToolResult.ok(
            "already a result",
            tool="integration.result",
        )

    registry.register(
        Tool(
            name="integration.result",
            description="Returns ToolResult.",
            handler=handler,
        )
    )

    executor = ToolExecutor(registry)

    result = executor.execute(
        "integration.result"
    )

    assert result.success
    assert result.value == "already a result"