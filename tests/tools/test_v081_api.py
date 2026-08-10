from riya.tools import ToolAPI


def test_api_can_create_tool():

    api = ToolAPI()

    tool = api.create(
        name="hello",
        description="Say hello.",
        handler=lambda: "hello",
    )

    assert tool.name == "hello"
    assert tool.description == "Say hello."
    assert api.exists("hello")


def test_api_can_register_tool():

    from riya.tools import Tool

    api = ToolAPI()

    tool = Tool(
        name="test",
        description="Test tool.",
        handler=lambda: "ok",
    )

    result = api.register(tool)

    assert result is tool
    assert api.exists("test")


def test_api_can_get_tool():

    api = ToolAPI()

    api.create(
        name="hello",
        description="Say hello.",
        handler=lambda: "hello",
    )

    tool = api.get("hello")

    assert tool is not None
    assert tool.name == "hello"


def test_api_get_missing_tool():

    api = ToolAPI()

    assert api.get("missing") is None


def test_api_can_list_tools():

    api = ToolAPI()

    api.create(
        name="one",
        description="First.",
        handler=lambda: 1,
    )

    api.create(
        name="two",
        description="Second.",
        handler=lambda: 2,
    )

    tools = api.list()

    assert len(tools) == 2


def test_api_can_remove_tool():

    api = ToolAPI()

    api.create(
        name="hello",
        description="Say hello.",
        handler=lambda: "hello",
    )

    assert api.remove("hello") is True
    assert api.exists("hello") is False


def test_api_remove_missing_tool():

    api = ToolAPI()

    assert api.remove("missing") is False


def test_api_can_disable_tool():

    api = ToolAPI()

    api.create(
        name="hello",
        description="Say hello.",
        handler=lambda: "hello",
    )

    assert api.disable("hello") is True

    tool = api.get("hello")

    assert tool is not None
    assert tool.enabled is False


def test_api_can_enable_tool():

    api = ToolAPI()

    api.create(
        name="hello",
        description="Say hello.",
        handler=lambda: "hello",
    )

    api.disable("hello")

    assert api.enable("hello") is True

    tool = api.get("hello")

    assert tool is not None
    assert tool.enabled is True


def test_api_enable_missing_tool():

    api = ToolAPI()

    assert api.enable("missing") is False


def test_api_disable_missing_tool():

    api = ToolAPI()

    assert api.disable("missing") is False


def test_api_can_execute_tool():

    api = ToolAPI()

    api.create(
        name="add",
        description="Add numbers.",
        handler=lambda a, b: a + b,
    )

    result = api.execute(
        "add",
        10,
        20,
    )

    assert result.success is True
    assert result.value == 30


def test_api_execute_disabled_tool():

    api = ToolAPI()

    api.create(
        name="hello",
        description="Say hello.",
        handler=lambda: "hello",
    )

    api.disable("hello")

    result = api.execute("hello")

    assert result.success is False
    assert result.error is not None


def test_api_metadata():

    api = ToolAPI()

    tool = api.create(
        name="hello",
        description="Say hello.",
        handler=lambda: "hello",
        metadata={
            "category": "general",
            "version": "1",
        },
    )

    assert tool.metadata["category"] == "general"
    assert tool.metadata["version"] == "1"