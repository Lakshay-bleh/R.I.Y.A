from riya.tools.api import ToolAPI
from riya.tools.definition import Tool
from riya.tools.registry import ToolRegistry


# ============================================================
# BUILT-IN TOOL HELPERS
# ============================================================

def builtin_handler():
    return "builtin"


def make_builtin(
    name="test_builtin",
    category="builtin",
    capabilities=None,
):
    return Tool(
        name=name,
        description=f"Built-in tool: {name}",
        handler=builtin_handler,
        metadata={
            "version": "1.0.0",
            "author": "RIYA",
            "category": category,
            "tags": ["builtin"],
            "capabilities": capabilities or ["read"],
            "input_description": "",
            "output_description": "",
            "risk": "safe",
        },
    )


# ============================================================
# BASIC BUILT-IN TOOL
# ============================================================

def test_builtin_is_a_tool():
    tool = make_builtin()

    assert isinstance(
        tool,
        Tool,
    )


def test_builtin_has_name():
    tool = make_builtin(
        name="filesystem"
    )

    assert tool.name == "filesystem"


def test_builtin_has_description():
    tool = make_builtin(
        name="filesystem"
    )

    assert tool.description


def test_builtin_has_handler():
    tool = make_builtin()

    assert callable(
        tool.handler
    )


# ============================================================
# BUILT-IN METADATA
# ============================================================

def test_builtin_category():
    tool = make_builtin()

    assert tool.metadata.category == "builtin"


def test_builtin_has_builtin_tag():
    tool = make_builtin()

    assert tool.metadata.has_tag(
        "builtin"
    )


def test_builtin_has_capability():
    tool = make_builtin(
        capabilities=["read"]
    )

    assert tool.metadata.has_capability(
        "read"
    )


def test_builtin_metadata_identifies_author():
    tool = make_builtin()

    assert tool.metadata.author == "RIYA"


# ============================================================
# REGISTRATION
# ============================================================

def test_builtin_can_register():
    registry = ToolRegistry()

    tool = make_builtin(
        name="filesystem"
    )

    registry.register(tool)

    assert registry.exists(
        "filesystem"
    )


def test_builtin_can_be_retrieved():
    registry = ToolRegistry()

    tool = make_builtin(
        name="filesystem"
    )

    registry.register(tool)

    retrieved = registry.get(
        "filesystem"
    )

    assert retrieved is tool


def test_builtin_can_be_discovered_by_category():
    registry = ToolRegistry()

    tool = make_builtin(
        name="filesystem"
    )

    registry.register(tool)

    results = registry.find(
        category="builtin"
    )

    assert tool in results


def test_builtin_can_be_discovered_by_tag():
    registry = ToolRegistry()

    tool = make_builtin(
        name="filesystem"
    )

    registry.register(tool)

    results = registry.find(
        tag="builtin"
    )

    assert tool in results


# ============================================================
# API INTEGRATION
# ============================================================

def test_builtin_can_register_through_api():
    api = ToolAPI()

    tool = make_builtin(
        name="filesystem"
    )

    api.register(tool)

    assert api.exists(
        "filesystem"
    )


def test_builtin_can_execute_through_api():
    api = ToolAPI()

    tool = make_builtin(
        name="filesystem"
    )

    api.register(tool)

    result = api.execute(
        "filesystem"
    )

    assert result.success
    assert result.value == "builtin"


# ============================================================
# MULTIPLE BUILT-INS
# ============================================================

def test_multiple_builtin_tools_can_coexist():
    api = ToolAPI()

    filesystem = make_builtin(
        name="filesystem"
    )

    shell = make_builtin(
        name="shell",
        capabilities=["execute"],
    )

    process = make_builtin(
        name="process",
        capabilities=["inspect"],
    )

    api.register_all(
        [
            filesystem,
            shell,
            process,
        ]
    )

    assert api.count() == 3

    assert api.exists(
        "filesystem"
    )

    assert api.exists(
        "shell"
    )

    assert api.exists(
        "process"
    )


def test_builtin_tools_are_listable():
    api = ToolAPI()

    api.register_all(
        [
            make_builtin("filesystem"),
            make_builtin("shell"),
            make_builtin("process"),
        ]
    )

    names = api.names()

    assert names == [
        "filesystem",
        "process",
        "shell",
    ]


# ============================================================
# BUILTIN DISCOVERY
# ============================================================

def test_builtin_tools_can_be_found_by_capability():
    api = ToolAPI()

    filesystem = make_builtin(
        name="filesystem",
        capabilities=["read"],
    )

    process = make_builtin(
        name="process",
        capabilities=["inspect"],
    )

    api.register_all(
        [
            filesystem,
            process,
        ]
    )

    results = api.find(
        capability="read"
    )

    assert filesystem in results
    assert process not in results


def test_builtin_tools_can_be_searched():
    api = ToolAPI()

    filesystem = make_builtin(
        name="filesystem"
    )

    api.register(filesystem)

    results = api.search(
        "filesystem"
    )

    assert filesystem in results


# ============================================================
# BUILTIN LIFECYCLE
# ============================================================

def test_builtin_starts_enabled():
    tool = make_builtin()

    assert tool.enabled


def test_builtin_can_be_disabled():
    api = ToolAPI()

    tool = make_builtin(
        name="filesystem"
    )

    api.register(tool)

    assert api.disable(
        "filesystem"
    )

    assert not tool.enabled


def test_builtin_can_be_reenabled():
    api = ToolAPI()

    tool = make_builtin(
        name="filesystem"
    )

    api.register(tool)

    api.disable(
        "filesystem"
    )

    assert api.enable(
        "filesystem"
    )

    assert tool.enabled


# ============================================================
# BUILTIN SAFETY
# ============================================================

def test_read_builtin_is_safe():
    tool = make_builtin(
        capabilities=["read"]
    )

    assert tool.metadata.risk == "safe"


def test_builtin_capabilities_are_explicit():
    tool = make_builtin(
        capabilities=[
            "read",
            "list",
        ]
    )

    assert tool.metadata.capabilities == [
        "read",
        "list",
    ]


# ============================================================
# BUILTIN IDENTITY
# ============================================================

def test_builtin_names_are_unique():
    api = ToolAPI()

    api.register(
        make_builtin("filesystem")
    )

    try:
        api.register(
            make_builtin("filesystem")
        )
        assert False
    except ValueError:
        assert True


def test_builtin_is_not_special_runtime_object():
    tool = make_builtin()

    assert isinstance(
        tool,
        Tool,
    )

    assert hasattr(
        tool,
        "execute",
    )

    assert hasattr(
        tool,
        "metadata",
    )