import pytest

from riya.tools.api import ToolAPI
from riya.tools.definition import Tool
from riya.tools.registry import ToolRegistry

from riya.tools.builtin.package import (
    PackageTool,
    create_package_tools,
)


EXPECTED_TOOLS = [
    "package.install",
    "package.install_data",
    "package.uninstall",
    "package.info",
    "package.list",
    "package.validate",
    "package.from_data",

    "package.registry.ensure",
    "package.registry.load",
    "package.registry.save",
    "package.registry.is_installed",
    "package.registry.get",
    "package.registry.register",
    "package.registry.unregister",

    "package.dependencies",
    "package.dependencies.missing",
    "package.dependencies.exists",
    "package.dependencies.missing_recursive",
    "package.dependencies.graph",
    "package.dependencies.resolve",

    "package.repository.ensure",
    "package.repository.load_all",
    "package.repository.save",
    "package.repository.validate_url",
    "package.repository.add",
    "package.repository.remove",
    "package.repository.exists",
    "package.repository.get",
    "package.repository.list",
    "package.repository.set_enabled",
    "package.repository.enable",
    "package.repository.disable",
    "package.repository.enabled",
    "package.repository.load",
    "package.repository.search",
    "package.repository.find",
    "package.repository.search_packages",

    "package.search",
    "package.search.format",

    "package.upgrade.available",
    "package.upgrade.check",
    "package.upgrade.check_all",
    "package.upgrade.should_update",

    "package.version.parse",
    "package.version.valid",
    "package.version.compare",
    "package.version.newer",
    "package.version.older",
    "package.version.same",
    "package.version.status",

    "package.lock.ensure",
    "package.lock.load",
    "package.lock.save",
    "package.lock.create",
    "package.lock.package",
    "package.lock.unlock",
    "package.lock.remove",
    "package.lock.update",
    "package.lock.is_locked",
    "package.lock.get",
    "package.lock.list",
    "package.lock.validate",
    "package.lock.check",

    "package.freeze",
    "package.freeze.text",
    "package.freeze.save",

    "package.environment.python",
    "package.environment.ensure_root",
    "package.environment.ensure_current",
    "package.environment.load_current",
    "package.environment.save_current",
    "package.environment.create",
    "package.environment.delete",
    "package.environment.open",
    "package.environment.close",
    "package.environment.current",
    "package.environment.list",
    "package.environment.exists",
    "package.environment.info",
    "package.environment.paths",

    "package.environment_manager.create",
    "package.environment_manager.delete",
    "package.environment_manager.open",
    "package.environment_manager.close",
    "package.environment_manager.current",
    "package.environment_manager.list",
    "package.environment_manager.info",
    "package.environment_manager.exists",
    "package.environment_manager.paths",

    "package.entry_point.register",
    "package.entry_point.unregister",
    "package.entry_point.exists",
    "package.entry_point.get",
    "package.entry_point.list",
    "package.entry_point.resolve",
    "package.entry_point.run",

    "package.cache.ensure",
    "package.cache.load",
    "package.cache.save",
    "package.cache.path",
    "package.cache.exists",
    "package.cache.get",
    "package.cache.package",
    "package.cache.remove",
    "package.cache.clear",
    "package.cache.list",
    "package.cache.size",
    "package.cache.checksum",

    "package.rollback.ensure",
    "package.rollback.load",
    "package.rollback.save",
    "package.rollback.exists",
    "package.rollback.get",
    "package.rollback.list",
    "package.rollback.backup",
    "package.rollback.restore",
    "package.rollback.remove",
    "package.rollback.clear",
    "package.rollback.version",
    "package.rollback.metadata",

    "package.manifest.path",
    "package.manifest.create",
    "package.manifest.load",
    "package.manifest.delete",

    "package.help",
    "package.help.exists",
    "package.help.format",
    "package.help.manager",

    "package.status",
    "package.validate_state",
    "package.ready",
    "package.summary",
    "package.verify_manager",
]


def test_full_package_tool_count():
    tools = create_package_tools()

    assert len(tools) == 133


def test_full_package_tool_names():
    tools = create_package_tools()

    names = [tool.name for tool in tools]

    assert names == EXPECTED_TOOLS


def test_all_package_tools_are_tool_instances():
    tools = create_package_tools()

    assert all(
        isinstance(tool, Tool)
        for tool in tools
    )


def test_package_tool_names_are_unique():
    tools = create_package_tools()

    names = [tool.name for tool in tools]

    assert len(names) == len(set(names))


def test_all_package_tools_have_handlers():
    tools = create_package_tools()

    for tool in tools:
        assert callable(tool.handler), tool.name


def test_all_package_tools_have_package_category():
    tools = create_package_tools()

    for tool in tools:
        assert tool.metadata.category == "package"


def test_all_package_tools_have_metadata():
    tools = create_package_tools()

    for tool in tools:
        assert tool.metadata.version
        assert tool.metadata.author
        assert "package" in tool.metadata.tags
        assert tool.metadata.capabilities


def test_package_registry_registration():
    registry = ToolRegistry()

    tools = create_package_tools()

    registered = registry.register_all(tools)

    assert len(registered) == 133
    assert registry.count() == 133


def test_package_api_registration():
    api = ToolAPI()

    tools = create_package_tools()

    api.register_all(tools)

    assert api.count() == 133

    assert api.names() == sorted(EXPECTED_TOOLS)


def test_package_api_discovery():
    api = ToolAPI()

    api.register_all(
        create_package_tools()
    )

    results = api.find(
        category="package"
    )

    assert len(results) == 133


def test_package_tool_can_be_constructed():
    package = PackageTool()

    assert package is not None


def test_package_list_exists():
    package = PackageTool()

    result = package.list()

    assert isinstance(result, dict)


def test_package_search_rejects_empty_query():
    package = PackageTool()

    with pytest.raises(ValueError):
        package.search("")


def test_package_search_rejects_non_string_query():
    package = PackageTool()

    with pytest.raises(TypeError):
        package.search(123)


def test_package_get_rejects_empty_name():
    package = PackageTool()

    with pytest.raises(ValueError):
        package.get("")


def test_package_exists_rejects_empty_name():
    package = PackageTool()

    with pytest.raises(ValueError):
        package.is_installed("")


def test_package_exists_rejects_non_string():
    package = PackageTool()

    with pytest.raises(TypeError):
        package.is_installed(123)


def test_package_repositories():
    package = PackageTool()

    result = package.repository_list()

    assert isinstance(result, (list, dict))


def test_package_environment_list():
    package = PackageTool()

    result = package.environment_list()

    assert isinstance(result, (list, dict))


@pytest.mark.parametrize(
    "tool_name",
    EXPECTED_TOOLS,
)
def test_every_declared_package_tool_is_registered(tool_name):
    api = ToolAPI()

    api.register_all(
        create_package_tools()
    )

    assert api.exists(tool_name)


@pytest.mark.parametrize(
    "tool_name",
    EXPECTED_TOOLS,
)
def test_every_package_tool_has_package_prefix(tool_name):
    assert tool_name.startswith(
        "package."
    )


def test_package_tools_can_be_registered_only_once():
    registry = ToolRegistry()

    tools = create_package_tools()

    registry.register_all(tools)

    assert registry.count() == 133

    with pytest.raises(ValueError):
        registry.register_all(tools)


def test_package_tool_replacement():
    registry = ToolRegistry()

    tools = create_package_tools()

    registry.register_all(tools)

    replacement = tools[0]

    registry.register(
        replacement,
        replace=True,
    )

    assert registry.count() == 133


def test_package_tools_are_discoverable_by_tags():
    api = ToolAPI()

    api.register_all(
        create_package_tools()
    )

    results = api.find(
        tag="package"
    )

    assert len(results) == 133


def test_package_read_tools_exist():
    tools = create_package_tools()

    names = {
        tool.name
        for tool in tools
    }

    expected = {
        "package.list",
        "package.info",
        "package.search",
        "package.registry.load",
        "package.registry.get",
        "package.dependencies",
        "package.repository.list",
        "package.version.valid",
        "package.lock.list",
        "package.environment.list",
        "package.cache.list",
        "package.rollback.list",
        "package.manifest.load",
        "package.help",
        "package.status",
    }

    assert expected <= names


def test_package_management_tools_exist():
    tools = create_package_tools()

    names = {
        tool.name
        for tool in tools
    }

    expected = {
        "package.install",
        "package.install_data",
        "package.uninstall",
        "package.registry.register",
        "package.registry.unregister",
        "package.environment.create",
        "package.environment.delete",
        "package.entry_point.run",
        "package.cache.package",
        "package.rollback.restore",
        "package.manifest.create",
    }

    assert expected <= names


def test_package_tools_have_risk_metadata():
    tools = create_package_tools()

    for tool in tools:
        risk = tool.metadata.get("risk")

        assert risk in {
            "safe",
            "low",
            "moderate",
            "dangerous",
        }


def test_dangerous_package_tools_are_marked_dangerous():
    tools = create_package_tools()

    dangerous = {
        tool.name
        for tool in tools
        if tool.metadata.get("risk") == "dangerous"
    }

    expected = {
        "package.install",
        "package.install_data",
        "package.uninstall",
        "package.registry.save",
        "package.registry.register",
        "package.registry.unregister",
        "package.repository.save",
        "package.repository.add",
        "package.repository.remove",
        "package.entry_point.register",
        "package.entry_point.unregister",
        "package.entry_point.run",
        "package.cache.save",
        "package.cache.remove",
        "package.cache.clear",
        "package.rollback.save",
        "package.rollback.backup",
        "package.rollback.restore",
        "package.rollback.remove",
        "package.rollback.clear",
        "package.manifest.delete",
        "package.environment.delete",
        "package.environment_manager.delete",
        "package.lock.save",
        "package.lock.create",
    }

    assert expected <= dangerous