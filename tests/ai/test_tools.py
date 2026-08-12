from riya.ai.tools import Tool, ToolRegistry


def test_tool_registry_register_and_call():
    reg = ToolRegistry()

    def echo(x):
        return x

    t = Tool(name="echo", description="echo", func=echo)
    reg.register(t)

    assert reg.find("echo") is t
    assert reg.call("echo", 1) == 1

    try:
        reg.register(t)
        assert False, "Should have raised"
    except ValueError:
        pass
