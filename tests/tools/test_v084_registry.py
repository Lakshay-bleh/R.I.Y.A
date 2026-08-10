import pytest

from riya.tools import (
    Tool,
    ToolAPI,
    ToolMetadata,
    ToolRegistry,
    ToolResult,
)
from riya.tools.result import ToolExecutionError


def make_tool(name="read_file", category="filesystem", **kwargs):
    return Tool(
        name=name,
        description=kwargs.pop("description", f"The {name} tool."),
        handler=kwargs.pop("handler", lambda *a, **k: "ok"),
        metadata=ToolMetadata(
            category=category,
            tags=kwargs.pop("tags", ["file"]),
            capabilities=kwargs.pop("capabilities", ["read"]),
        ),
        **kwargs,
    )


# ============================================================
# v0.8.4 REGISTRATION
# ============================================================


def test_register_returns_the_tool():
    registry = ToolRegistry()

    tool = make_tool()

    assert registry.register(tool) is tool


def test_duplicate_registration_raises():
    registry = ToolRegistry()

    registry.register(make_tool())

    with pytest.raises(ValueError):
        registry.register(make_tool())


def test_duplicate_registration_with_replace():
    registry = ToolRegistry()

    registry.register(make_tool(description="First."))

    replacement = make_tool(description="Second.")

    registry.register(replacement, replace=True)

    assert registry.get("read_file") is replacement
    assert registry.count() == 1


def test_register_rejects_non_tools():
    registry = ToolRegistry()

    with pytest.raises(TypeError):
        registry.register("not a tool")


def test_register_all():
    registry = ToolRegistry()

    registry.register_all(
        [
            make_tool("read_file"),
            make_tool("write_file"),
        ]
    )

    assert registry.count() == 2


def test_register_all_is_all_or_nothing():
    registry = ToolRegistry()

    registry.register(make_tool("read_file"))

    with pytest.raises(ValueError):
        registry.register_all(
            [
                make_tool("write_file"),
                make_tool("read_file"),
            ]
        )

    # write_file must not have slipped in before the clash was found.
    assert not registry.exists("write_file")


def test_register_all_rejects_duplicates_within_the_batch():
    registry = ToolRegistry()

    with pytest.raises(ValueError):
        registry.register_all(
            [
                make_tool("read_file"),
                make_tool("read_file"),
            ]
        )

    assert registry.count() == 0


def test_clear():
    registry = ToolRegistry()

    registry.register_all(
        [make_tool("a"), make_tool("b")]
    )

    assert registry.clear() == 2
    assert registry.count() == 0


# ============================================================
# v0.8.5 DISCOVERY
# ============================================================


def test_find_by_category():
    registry = ToolRegistry()

    wanted = make_tool("read_file", category="filesystem")
    registry.register(wanted)
    registry.register(make_tool("run", category="shell"))

    found = registry.find(category="filesystem")

    assert [tool.name for tool in found] == [wanted.name]


def test_find_by_tag():
    registry = ToolRegistry()

    registry.register(make_tool("read_file", tags=["file"]))
    registry.register(make_tool("run", tags=["exec"]))

    found = registry.find(tag="exec")

    assert [tool.name for tool in found] == ["run"]


def test_find_by_capability():
    registry = ToolRegistry()

    registry.register(make_tool("read_file", capabilities=["read"]))
    registry.register(make_tool("write_file", capabilities=["write"]))

    found = registry.find(capability="write")

    assert [tool.name for tool in found] == ["write_file"]


def test_find_filters_combine():
    registry = ToolRegistry()

    wanted = make_tool(
        "read_file",
        category="filesystem",
        capabilities=["read"],
    )

    registry.register(wanted)

    registry.register(
        make_tool(
            "run",
            category="shell",
            capabilities=["read"],
        )
    )

    found = registry.find(
        category="filesystem",
        capability="read",
    )

    assert [tool.name for tool in found] == [wanted.name]


def test_find_enabled_only():
    registry = ToolRegistry()

    disabled = make_tool("read_file")
    disabled.disable()

    registry.register(disabled)
    registry.register(make_tool("write_file"))

    found = registry.find(enabled_only=True)

    assert [tool.name for tool in found] == ["write_file"]


def test_find_with_no_filters_returns_everything():
    registry = ToolRegistry()

    registry.register_all([make_tool("a"), make_tool("b")])

    assert len(registry.find()) == 2


def test_search_matches_name_and_description():
    registry = ToolRegistry()

    registry.register(
        make_tool("read_file", description="Read from disk.")
    )

    registry.register(
        make_tool("run", description="Execute a command.")
    )

    assert [t.name for t in registry.search("read")] == ["read_file"]
    assert [t.name for t in registry.search("execute")] == ["run"]


def test_search_is_case_insensitive():
    registry = ToolRegistry()

    registry.register(make_tool("read_file"))

    assert registry.search("READ")


def test_search_with_blank_query():
    registry = ToolRegistry()

    registry.register(make_tool())

    assert registry.search("   ") == []


def test_search_rejects_non_strings():
    registry = ToolRegistry()

    with pytest.raises(TypeError):
        registry.search(123)


def test_categories_tags_capabilities():
    registry = ToolRegistry()

    registry.register(
        make_tool(
            "read_file",
            category="filesystem",
            tags=["file"],
            capabilities=["read"],
        )
    )

    registry.register(
        make_tool(
            "run",
            category="shell",
            tags=["exec"],
            capabilities=["execute"],
        )
    )

    assert registry.categories() == ["filesystem", "shell"]
    assert registry.tags() == ["exec", "file"]
    assert registry.capabilities() == ["execute", "read"]


# ============================================================
# v0.8.6 LOOKUP
# ============================================================


def test_require_returns_the_tool():
    registry = ToolRegistry()

    tool = registry.register(make_tool())

    assert registry.require("read_file") is tool


def test_require_raises_for_unknown_tool():
    registry = ToolRegistry()

    registry.register(make_tool("read_file"))

    with pytest.raises(KeyError) as error:
        registry.require("missing")

    # The message should say what is actually available.
    assert "read_file" in str(error.value)


def test_names_are_sorted():
    registry = ToolRegistry()

    registry.register_all(
        [make_tool("zebra"), make_tool("alpha")]
    )

    assert registry.names() == ["alpha", "zebra"]


def test_registry_dunders():
    registry = ToolRegistry()

    registry.register(make_tool("read_file"))

    assert "read_file" in registry
    assert len(registry) == 1
    assert [tool.name for tool in registry] == ["read_file"]
    assert "tools=1" in repr(registry)


def test_list_enabled_only():
    registry = ToolRegistry()

    disabled = make_tool("read_file")
    disabled.disable()

    registry.register(disabled)
    registry.register(make_tool("write_file"))

    assert len(registry.list()) == 2
    assert len(registry.list(enabled_only=True)) == 1


# ============================================================
# v0.8.7 EXECUTION
# ============================================================


def test_execute_success():
    api = ToolAPI()

    api.create("add", "Add numbers.", lambda a, b: a + b)

    result = api.execute("add", 2, 3)

    assert result.success
    assert result.value == 5
    assert result.tool == "add"
    assert result.duration is not None


def test_execute_missing_tool():
    api = ToolAPI()

    result = api.execute("nope")

    assert not result.success
    assert "not found" in result.error
    assert result.tool == "nope"


def test_execute_disabled_tool():
    api = ToolAPI()

    api.create("add", "Add numbers.", lambda a, b: a + b)
    api.disable("add")

    result = api.execute("add", 1, 2)

    assert not result.success
    assert "disabled" in result.error


def test_execute_catches_handler_errors():
    api = ToolAPI()

    def explode():
        raise RuntimeError("boom")

    api.create("explode", "Always fails.", explode)

    result = api.execute("explode")

    assert not result.success
    assert "RuntimeError" in result.error
    assert "boom" in result.error


def test_execute_catches_bad_arguments():
    api = ToolAPI()

    api.create("add", "Add numbers.", lambda a, b: a + b)

    result = api.execute("add", 1)

    assert not result.success
    assert "TypeError" in result.error


def test_handler_returning_tool_result_is_passed_through():
    api = ToolAPI()

    api.create(
        "custom",
        "Returns its own result.",
        lambda: ToolResult.failure("handled internally"),
    )

    result = api.execute("custom")

    assert not result.success
    assert result.error == "handled internally"
    assert result.tool == "custom"


def test_execute_all_runs_every_call():
    api = ToolAPI()

    api.create("add", "Add.", lambda a, b: a + b)
    api.create("explode", "Fails.", lambda: 1 / 0)

    results = api.execute_all(
        [
            ("add", (1, 2)),
            "explode",
            ("add", (5, 5)),
        ]
    )

    assert [r.success for r in results] == [True, False, True]
    assert results[0].value == 3
    assert results[2].value == 10


# ============================================================
# v0.8.8 RESULT FORMAT
# ============================================================


def test_result_is_truthy_on_success():
    assert ToolResult.ok(1)
    assert not ToolResult.failure("nope")


def test_unwrap_returns_value():
    assert ToolResult.ok(42).unwrap() == 42


def test_unwrap_raises_on_failure():
    with pytest.raises(ToolExecutionError):
        ToolResult.failure("nope").unwrap()


def test_unwrap_or_returns_default():
    assert ToolResult.failure("nope").unwrap_or(7) == 7
    assert ToolResult.ok(1).unwrap_or(7) == 1


def test_result_to_dict():
    result = ToolResult.ok(
        5,
        metadata={"note": "x"},
        tool="add",
        duration=0.1,
    )

    data = result.to_dict()

    assert data["success"] is True
    assert data["value"] == 5
    assert data["error"] is None
    assert data["metadata"] == {"note": "x"}
    assert data["tool"] == "add"
    assert data["duration"] == 0.1


def test_failure_error_is_always_a_string():
    assert ToolResult.failure(ValueError("bad")).error == "bad"


def test_result_repr_distinguishes_outcomes():
    assert "success=True" in repr(ToolResult.ok(1))
    assert "success=False" in repr(ToolResult.failure("x"))
