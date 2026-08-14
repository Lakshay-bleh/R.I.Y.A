from riya.ai.api import get_tool_service, reset_state
from riya.tools.builtin import create_system_info_tools
from riya.tools.safety import SafetyPolicy


def teardown_function():
    reset_state()


def test_get_tool_service_registers_the_curated_set():
    service = get_tool_service()

    names = {tool.name for tool in service.list_tools()}

    expected = {
        "app.launch",
        "app.open",
        "app.exists",
        "app.which",
        "app.close",
        "process.list",
        "process.get",
        "process.exists",
    }
    expected |= {tool.name for tool in create_system_info_tools()}

    assert names == expected


def test_get_tool_service_does_not_register_process_kill_directly():
    service = get_tool_service()

    assert service.get_tool("process.kill") is None


def test_get_tool_service_does_not_register_shell():
    service = get_tool_service()

    names = {tool.name for tool in service.list_tools()}

    assert not any(name.startswith("shell.") for name in names)


def test_get_tool_service_does_not_register_filesystem_network_package_workspace():
    service = get_tool_service()

    names = {tool.name for tool in service.list_tools()}

    disallowed_prefixes = ("fs.", "filesystem.", "network.", "package.", "workspace.")

    assert not any(
        name.startswith(disallowed_prefixes) for name in names
    )


def test_get_tool_service_has_a_safety_policy():
    service = get_tool_service()

    assert isinstance(service.api.safety, SafetyPolicy)


def test_get_tool_service_is_memoized():
    first = get_tool_service()
    second = get_tool_service()

    assert first is second
