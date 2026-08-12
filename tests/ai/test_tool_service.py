from riya.ai.tool_service import ToolService


def test_tool_service_register_and_execute():
    service = ToolService()

    def echo(x):
        return x

    tool = service.register_tool(
        name="echo",
        description="Echo input.",
        handler=echo,
    )

    assert tool.name == "echo"
    result = service.execute_tool("echo", "hello")
    assert result.success is True
    assert result.value == "hello"
