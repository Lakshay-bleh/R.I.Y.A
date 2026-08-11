from riya.tools.schema import ToolSchema


def test_schema_starts_empty():
    schema = ToolSchema()

    assert schema.arguments == {}


def test_schema_add_argument():
    schema = ToolSchema()

    schema.add(
        "name",
        str,
    )

    assert schema.has("name")
    assert schema.names() == ["name"]


def test_schema_get_argument():
    schema = ToolSchema()

    schema.add("name", str)

    definition = schema.get("name")

    assert definition["type"] is str
    assert definition["required"] is True


def test_schema_optional_argument():
    schema = ToolSchema()

    schema.add(
        "name",
        str,
        required=False,
        default="RIYA",
    )

    errors = schema.validate({})

    assert errors == []


def test_schema_missing_required_argument():
    schema = ToolSchema()

    schema.add("name", str)

    errors = schema.validate({})

    assert errors
    assert "name" in errors[0]


def test_schema_rejects_wrong_type():
    schema = ToolSchema()

    schema.add("name", str)

    errors = schema.validate(
        {
            "name": 123,
        }
    )

    assert errors


def test_schema_accepts_correct_type():
    schema = ToolSchema()

    schema.add("name", str)

    errors = schema.validate(
        {
            "name": "RIYA",
        }
    )

    assert errors == []


def test_schema_serialization():
    schema = ToolSchema()

    schema.add("name", str)
    schema.add(
        "count",
        int,
        required=False,
        default=1,
    )

    data = schema.serialize()

    assert data["name"]["type"] == "str"
    assert data["name"]["required"] is True

    assert data["count"]["type"] == "int"
    assert data["count"]["required"] is False
    assert data["count"]["default"] == 1