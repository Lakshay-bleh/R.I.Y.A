from riya.tools.metadata import ToolMetadata
from riya.tools.definition import Tool


def test_metadata_defaults():
    metadata = ToolMetadata()

    assert metadata.version == "1.0.0"
    assert metadata.author == ""
    assert metadata.category == "general"
    assert metadata.tags == []
    assert metadata.capabilities == []


def test_metadata_fields():
    metadata = ToolMetadata(
        version="2.0.0",
        author="RIYA",
        category="filesystem",
        tags=[
            "file",
            "filesystem",
        ],
        capabilities=[
            "read",
            "write",
        ],
        input_description="A file path.",
        output_description="File contents.",
    )

    assert metadata.version == "2.0.0"
    assert metadata.author == "RIYA"
    assert metadata.category == "filesystem"

    assert "file" in metadata.tags
    assert "filesystem" in metadata.tags

    assert "read" in metadata.capabilities
    assert "write" in metadata.capabilities


def test_metadata_to_dict():
    metadata = ToolMetadata(
        version="1.2.0",
        author="RIYA",
        category="system",
        tags=["system"],
        capabilities=["info"],
    )

    data = metadata.to_dict()

    assert data["version"] == "1.2.0"
    assert data["author"] == "RIYA"
    assert data["category"] == "system"
    assert data["tags"] == ["system"]
    assert data["capabilities"] == ["info"]


def test_metadata_from_dict():
    data = {
        "version": "2.0.0",
        "author": "RIYA",
        "category": "filesystem",
        "tags": ["file"],
        "capabilities": ["read"],
        "input_description": "Path",
        "output_description": "Contents",
    }

    metadata = ToolMetadata.from_dict(data)

    assert metadata.version == "2.0.0"
    assert metadata.author == "RIYA"
    assert metadata.category == "filesystem"
    assert metadata.tags == ["file"]
    assert metadata.capabilities == ["read"]


def test_metadata_round_trip():
    original = ToolMetadata(
        version="1.5.0",
        author="RIYA",
        category="network",
        tags=["network", "http"],
        capabilities=["request"],
    )

    restored = ToolMetadata.from_dict(
        original.to_dict()
    )

    assert restored.to_dict() == original.to_dict()


def test_metadata_has_tag():
    metadata = ToolMetadata(
        tags=["file", "filesystem"]
    )

    assert metadata.has_tag("file")
    assert metadata.has_tag("filesystem")
    assert not metadata.has_tag("network")


def test_metadata_has_capability():
    metadata = ToolMetadata(
        capabilities=[
            "read",
            "write",
        ]
    )

    assert metadata.has_capability("read")
    assert metadata.has_capability("write")
    assert not metadata.has_capability("execute")


def test_metadata_add_tag():
    metadata = ToolMetadata()

    metadata.add_tag("filesystem")

    assert metadata.tags == ["filesystem"]

    metadata.add_tag("filesystem")

    assert metadata.tags == ["filesystem"]


def test_metadata_remove_tag():
    metadata = ToolMetadata(
        tags=["filesystem"]
    )

    metadata.remove_tag("filesystem")

    assert metadata.tags == []


def test_metadata_add_capability():
    metadata = ToolMetadata()

    metadata.add_capability("read")

    assert metadata.capabilities == ["read"]

    metadata.add_capability("read")

    assert metadata.capabilities == ["read"]


def test_metadata_remove_capability():
    metadata = ToolMetadata(
        capabilities=["read"]
    )

    metadata.remove_capability("read")

    assert metadata.capabilities == []


def test_metadata_rejects_invalid_tags():
    try:
        ToolMetadata(
            tags="filesystem"
        )
        assert False
    except TypeError:
        assert True


def test_metadata_rejects_invalid_capabilities():
    try:
        ToolMetadata(
            capabilities="read"
        )
        assert False
    except TypeError:
        assert True


def test_tool_accepts_metadata():
    metadata = ToolMetadata(
        version="1.0.0",
        author="RIYA",
        category="filesystem",
        tags=["file"],
        capabilities=["read"],
    )

    tool = Tool(
        name="read_file",
        description="Read a file.",
        handler=lambda path: path,
        metadata=metadata,
    )

    assert tool.metadata is metadata
    assert tool.metadata.category == "filesystem"


def test_tool_accepts_metadata_dictionary():
    tool = Tool(
        name="read_file",
        description="Read a file.",
        handler=lambda path: path,
        metadata={
            "version": "1.0.0",
            "author": "RIYA",
            "category": "filesystem",
            "tags": ["file"],
            "capabilities": ["read"],
        },
    )

    assert isinstance(
        tool.metadata,
        ToolMetadata,
    )

    assert tool.metadata.category == "filesystem"


def test_tool_metadata_serializes():
    tool = Tool(
        name="read_file",
        description="Read a file.",
        handler=lambda path: path,
        metadata={
            "category": "filesystem",
            "tags": ["file"],
            "capabilities": ["read"],
        },
    )

    data = tool.to_dict()

    assert data["metadata"]["category"] == (
        "filesystem"
    )

    assert data["metadata"]["tags"] == [
        "file"
    ]

    assert data["metadata"]["capabilities"] == [
        "read"
    ]