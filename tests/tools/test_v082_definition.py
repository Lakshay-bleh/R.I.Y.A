import pytest

from riya.tools.definition import ToolDefinition


# ============================================================
# HANDLER
# ============================================================

def hello_handler(name="world"):
    return f"Hello, {name}!"


# ============================================================
# BASIC DEFINITION
# ============================================================

def test_tool_definition_creation():

    tool = ToolDefinition(
        name="hello",
        description="Say hello.",
        handler=hello_handler,
    )

    assert tool.name == "hello"
    assert tool.description == "Say hello."
    assert tool.handler is hello_handler


# ============================================================
# SCHEMAS
# ============================================================

def test_tool_definition_input_schema():

    schema = {
        "type": "object",
        "properties": {
            "name": {
                "type": "string"
            }
        },
    }

    tool = ToolDefinition(
        name="hello",
        description="Say hello.",
        handler=hello_handler,
        input_schema=schema,
    )

    assert tool.input_schema == schema


def test_tool_definition_output_schema():

    schema = {
        "type": "string"
    }

    tool = ToolDefinition(
        name="hello",
        description="Say hello.",
        handler=hello_handler,
        output_schema=schema,
    )

    assert tool.output_schema == schema


# ============================================================
# DEFAULTS
# ============================================================

def test_schemas_default_to_empty_dict():

    tool = ToolDefinition(
        name="hello",
        description="Say hello.",
        handler=hello_handler,
    )

    assert tool.input_schema == {}
    assert tool.output_schema == {}


# ============================================================
# VALIDATION
# ============================================================

def test_empty_name_fails():

    with pytest.raises(ValueError):

        ToolDefinition(
            name="",
            description="Say hello.",
            handler=hello_handler,
        )


def test_whitespace_name_fails():

    with pytest.raises(ValueError):

        ToolDefinition(
            name="   ",
            description="Say hello.",
            handler=hello_handler,
        )


def test_non_string_name_fails():

    with pytest.raises(TypeError):

        ToolDefinition(
            name=123,
            description="Say hello.",
            handler=hello_handler,
        )


def test_empty_description_fails():

    with pytest.raises(ValueError):

        ToolDefinition(
            name="hello",
            description="",
            handler=hello_handler,
        )


def test_non_string_description_fails():

    with pytest.raises(TypeError):

        ToolDefinition(
            name="hello",
            description=123,
            handler=hello_handler,
        )


def test_non_callable_handler_fails():

    with pytest.raises(TypeError):

        ToolDefinition(
            name="hello",
            description="Say hello.",
            handler="not callable",
        )


def test_input_schema_must_be_dict():

    with pytest.raises(TypeError):

        ToolDefinition(
            name="hello",
            description="Say hello.",
            handler=hello_handler,
            input_schema=[],
        )


def test_output_schema_must_be_dict():

    with pytest.raises(TypeError):

        ToolDefinition(
            name="hello",
            description="Say hello.",
            handler=hello_handler,
            output_schema=[],
        )


# ============================================================
# VALIDATE
# ============================================================

def test_validate_returns_true():

    tool = ToolDefinition(
        name="hello",
        description="Say hello.",
        handler=hello_handler,
    )

    assert tool.validate() is True


# ============================================================
# SERIALIZATION
# ============================================================

def test_to_dict():

    tool = ToolDefinition(
        name="hello",
        description="Say hello.",
        handler=hello_handler,
        input_schema={
            "type": "object"
        },
        output_schema={
            "type": "string"
        },
    )

    data = tool.to_dict()

    assert data["name"] == "hello"
    assert data["description"] == "Say hello."

    assert data["input_schema"] == {
        "type": "object"
    }

    assert data["output_schema"] == {
        "type": "string"
    }


def test_to_dict_does_not_store_handler():

    tool = ToolDefinition(
        name="hello",
        description="Say hello.",
        handler=hello_handler,
    )

    data = tool.to_dict()

    assert "handler" not in data


# ============================================================
# HANDLER STILL WORKS
# ============================================================

def test_handler_can_be_called():

    tool = ToolDefinition(
        name="hello",
        description="Say hello.",
        handler=hello_handler,
    )

    result = tool.handler("RIYA")

    assert result == "Hello, RIYA!"


# ============================================================
# REPRESENTATION
# ============================================================

def test_repr():

    tool = ToolDefinition(
        name="hello",
        description="Say hello.",
        handler=hello_handler,
    )

    representation = repr(tool)

    assert "ToolDefinition" in representation
    assert "hello" in representation