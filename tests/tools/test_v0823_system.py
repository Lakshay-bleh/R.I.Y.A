import os
import platform
import sys

from riya.tools.api import ToolAPI
from riya.tools.builtin.system import (
    SystemInfoTool,
    create_system_info_tools,
)
from riya.tools.registry import ToolRegistry
from riya.tools.safety import (
    RiskLevel,
    is_dangerous,
    risk_of,
)


def test_system_tool_exists():
    system = SystemInfoTool()

    assert system is not None


def test_os_information():
    system = SystemInfoTool()

    result = system.os()

    assert isinstance(result, dict)
    assert result["system"] == platform.system()
    assert "release" in result
    assert "version" in result


def test_hostname():
    system = SystemInfoTool()

    result = system.hostname()

    assert isinstance(result, str)
    assert result


def test_architecture():
    system = SystemInfoTool()

    result = system.architecture()

    assert result == platform.machine()


def test_python_version():
    system = SystemInfoTool()

    result = system.python()

    assert result == platform.python_version()


def test_cpu_information():
    system = SystemInfoTool()

    result = system.cpu()

    assert isinstance(result, dict)
    assert "count" in result
    assert "processor" in result
    assert result["count"] == os.cpu_count()


def test_memory_information():
    system = SystemInfoTool()

    result = system.memory()

    assert isinstance(result, dict)


def test_user_information():
    system = SystemInfoTool()

    result = system.user()

    assert isinstance(result, str)
    assert result


def test_complete_system_information():
    system = SystemInfoTool()

    result = system.info()

    assert isinstance(result, dict)

    assert "os" in result
    assert "hostname" in result
    assert "architecture" in result
    assert "python" in result
    assert "cpu" in result
    assert "memory" in result
    assert "user" in result


def test_create_system_info_tools():
    tools = create_system_info_tools()

    assert len(tools) == 8

    names = [
        tool.name
        for tool in tools
    ]

    assert names == [
        "system.os",
        "system.hostname",
        "system.architecture",
        "system.python",
        "system.cpu",
        "system.memory",
        "system.user",
        "system.info",
    ]


def test_system_tools_have_system_category():
    tools = create_system_info_tools()

    assert all(
        tool.metadata.category == "system"
        for tool in tools
    )


def test_system_tools_are_safe():
    tools = create_system_info_tools()

    for tool in tools:
        assert tool.metadata.risk == "safe"
        assert risk_of(tool) == RiskLevel.SAFE
        assert not is_dangerous(tool)


def test_system_tools_are_read_only():
    tools = create_system_info_tools()

    for tool in tools:
        assert tool.metadata.has_capability(
            "read"
        )


def test_system_tools_register():
    registry = ToolRegistry()

    registry.register_all(
        create_system_info_tools()
    )

    assert registry.count() == 8


def test_system_tools_discovery():
    api = ToolAPI()

    api.register_all(
        create_system_info_tools()
    )

    results = api.find(
        category="system"
    )

    assert len(results) == 8


def test_system_info_through_api():
    api = ToolAPI()

    api.register_all(
        create_system_info_tools()
    )

    result = api.execute(
        "system.info"
    )

    assert result.success

    value = result.value

    assert "os" in value
    assert "hostname" in value
    assert "cpu" in value
    assert "memory" in value
    assert "python" in value


def test_system_hostname_through_api():
    api = ToolAPI()

    api.register_all(
        create_system_info_tools()
    )

    result = api.execute(
        "system.hostname"
    )

    assert result.success
    assert result.value


def test_system_python_through_api():
    api = ToolAPI()

    api.register_all(
        create_system_info_tools()
    )

    result = api.execute(
        "system.python"
    )

    assert result.success
    assert result.value == platform.python_version()


def test_system_tools_are_discoverable_by_read():
    api = ToolAPI()

    api.register_all(
        create_system_info_tools()
    )

    results = api.find(
        capability="read"
    )

    names = {
        tool.name
        for tool in results
    }

    assert "system.info" in names
    assert "system.cpu" in names
    assert "system.memory" in names
