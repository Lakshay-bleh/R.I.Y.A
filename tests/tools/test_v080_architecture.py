from riya.tools import (
    Tool,
    ToolExecutor,
    ToolRegistry,
    ToolResult,
)


def test_tool_can_be_created():

    def hello():
        return "Hello RIYA"

    tool = Tool(
        name="hello",
        description="Say hello.",
        handler=hello,
    )

    assert tool.name == "hello"
    assert tool.description == "Say hello."
    assert tool.enabled is True


def test_tool_can_execute():

    def add(a, b):
        return a + b

    tool = Tool(
        name="add",
        description="Add two numbers.",
        handler=add,
    )

    result = tool.execute(
        2,
        3,
    )

    assert result == 5


def test_registry_registers_tool():

    def hello():
        return "hello"

    tool = Tool(
        name="hello",
        description="Say hello.",
        handler=hello,
    )

    registry = ToolRegistry()

    registry.register(tool)

    assert registry.exists("hello")
    assert registry.get("hello") is tool


def test_registry_lists_tools():

    registry = ToolRegistry()

    registry.register(
        Tool(
            name="one",
            description="Tool one.",
            handler=lambda: 1,
        )
    )

    registry.register(
        Tool(
            name="two",
            description="Tool two.",
            handler=lambda: 2,
        )
    )

    tools = registry.list()

    assert len(tools) == 2


def test_registry_removes_tool():

    registry = ToolRegistry()

    registry.register(
        Tool(
            name="hello",
            description="Say hello.",
            handler=lambda: "hello",
        )
    )

    assert registry.remove("hello") is True
    assert registry.exists("hello") is False


def test_executor_runs_tool():

    registry = ToolRegistry()

    registry.register(
        Tool(
            name="hello",
            description="Say hello.",
            handler=lambda: "hello",
        )
    )

    executor = ToolExecutor(
        registry
    )

    result = executor.execute(
        "hello"
    )

    assert isinstance(
        result,
        ToolResult,
    )

    assert result.success is True
    assert result.value == "hello"


def test_executor_handles_missing_tool():

    registry = ToolRegistry()

    executor = ToolExecutor(
        registry
    )

    result = executor.execute(
        "missing"
    )

    assert result.success is False
    assert result.error is not None


def test_executor_handles_disabled_tool():

    registry = ToolRegistry()

    registry.register(
        Tool(
            name="hello",
            description="Say hello.",
            handler=lambda: "hello",
            enabled=False,
        )
    )

    executor = ToolExecutor(
        registry
    )

    result = executor.execute(
        "hello"
    )

    assert result.success is False