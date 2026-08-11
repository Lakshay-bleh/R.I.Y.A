import os
import sys

from riya.tools.api import ToolAPI
from riya.tools.builtin.application import (
    ApplicationLauncher,
    create_application_tools,
)
from riya.tools.registry import ToolRegistry
from riya.tools.safety import (
    ApprovalStore,
    RiskLevel,
    SafetyPolicy,
    is_dangerous,
    risk_of,
)


def test_application_launcher_exists():
    launcher = ApplicationLauncher()

    assert launcher is not None


def test_exists_for_python():
    launcher = ApplicationLauncher()

    assert launcher.exists(
        sys.executable
    )


def test_exists_for_missing_application():
    launcher = ApplicationLauncher()

    assert not launcher.exists(
        "riya_application_that_does_not_exist"
    )


def test_which_python():
    launcher = ApplicationLauncher()

    result = launcher.which(
        sys.executable
    )

    assert result is not None
    assert os.path.exists(result)


def test_which_missing_application():
    launcher = ApplicationLauncher()

    result = launcher.which(
        "riya_application_that_does_not_exist"
    )

    assert result is None


def test_exists_rejects_non_string():
    launcher = ApplicationLauncher()

    try:
        launcher.exists(123)
        assert False
    except TypeError:
        assert True


def test_exists_rejects_empty_application():
    launcher = ApplicationLauncher()

    try:
        launcher.exists("")
        assert False
    except ValueError:
        assert True


def test_exists_rejects_whitespace_application():
    launcher = ApplicationLauncher()

    try:
        launcher.exists("   ")
        assert False
    except ValueError:
        assert True


def test_exists_rejects_embedded_arguments():
    launcher = ApplicationLauncher()

    try:
        launcher.exists(
            "python -c"
        )
        assert False
    except ValueError:
        assert True


def test_launch_missing_application():
    launcher = ApplicationLauncher()

    try:
        launcher.launch(
            "riya_application_that_does_not_exist"
        )
        assert False
    except FileNotFoundError:
        assert True


def test_launch_rejects_non_string_application():
    launcher = ApplicationLauncher()

    try:
        launcher.launch(123)
        assert False
    except TypeError:
        assert True


def test_launch_rejects_non_string_arguments():
    launcher = ApplicationLauncher()

    try:
        launcher.launch(
            sys.executable,
            123,
        )
        assert False
    except TypeError:
        assert True


def test_launch_python_without_wait():
    launcher = ApplicationLauncher()

    result = launcher.launch(
        sys.executable,
        "-c",
        "pass",
    )

    assert result["started"] is True
    assert result["completed"] is False
    assert result["pid"] > 0

    os.waitpid(
        result["pid"],
        0,
    )


def test_launch_python_with_wait():
    launcher = ApplicationLauncher()

    result = launcher.launch(
        sys.executable,
        "-c",
        "raise SystemExit(0)",
        wait=True,
    )

    assert result["started"] is True
    assert result["completed"] is True
    assert result["returncode"] == 0
    assert result["pid"] > 0


def test_launch_python_nonzero_return():
    launcher = ApplicationLauncher()

    result = launcher.launch(
        sys.executable,
        "-c",
        "raise SystemExit(7)",
        wait=True,
    )

    assert result["started"] is True
    assert result["completed"] is True
    assert result["returncode"] == 7


def test_launch_wait_rejects_non_boolean():
    launcher = ApplicationLauncher()

    try:
        launcher.launch(
            sys.executable,
            wait=1,
        )
        assert False
    except TypeError:
        assert True


def test_open_rejects_non_string():
    launcher = ApplicationLauncher()

    try:
        launcher.open(123)
        assert False
    except TypeError:
        assert True


def test_open_rejects_empty_target():
    launcher = ApplicationLauncher()

    try:
        launcher.open("")
        assert False
    except ValueError:
        assert True


def test_create_application_tools():
    tools = create_application_tools()

    assert len(tools) == 4

    names = [
        tool.name
        for tool in tools
    ]

    assert names == [
        "app.launch",
        "app.exists",
        "app.which",
        "app.open",
    ]


def test_application_category():
    tools = create_application_tools()

    assert all(
        tool.metadata.category == "application"
        for tool in tools
    )


def test_launch_is_dangerous():
    tools = create_application_tools()

    tool = next(
        tool
        for tool in tools
        if tool.name == "app.launch"
    )

    assert tool.metadata.risk == "dangerous"
    assert risk_of(tool) == RiskLevel.DANGEROUS
    assert is_dangerous(tool)


def test_open_is_dangerous():
    tools = create_application_tools()

    tool = next(
        tool
        for tool in tools
        if tool.name == "app.open"
    )

    assert tool.metadata.risk == "dangerous"
    assert risk_of(tool) == RiskLevel.DANGEROUS
    assert is_dangerous(tool)


def test_exists_is_safe():
    tools = create_application_tools()

    tool = next(
        tool
        for tool in tools
        if tool.name == "app.exists"
    )

    assert tool.metadata.risk == "safe"
    assert risk_of(tool) == RiskLevel.SAFE
    assert not is_dangerous(tool)


def test_which_is_safe():
    tools = create_application_tools()

    tool = next(
        tool
        for tool in tools
        if tool.name == "app.which"
    )

    assert tool.metadata.risk == "safe"
    assert risk_of(tool) == RiskLevel.SAFE
    assert not is_dangerous(tool)


def test_application_tools_register():
    registry = ToolRegistry()

    registry.register_all(
        create_application_tools()
    )

    assert registry.count() == 4


def test_application_discovery():
    api = ToolAPI()

    api.register_all(
        create_application_tools()
    )

    results = api.find(
        category="application"
    )

    assert len(results) == 4


def test_application_launch_discovery():
    api = ToolAPI()

    api.register_all(
        create_application_tools()
    )

    results = api.find(
        capability="launch"
    )

    names = {
        tool.name
        for tool in results
    }

    assert "app.launch" in names
    assert "app.open" in names


def test_app_exists_through_api():
    api = ToolAPI()

    api.register_all(
        create_application_tools()
    )

    result = api.execute(
        "app.exists",
        sys.executable,
    )

    assert result.success
    assert result.value is True


def test_app_which_through_api():
    api = ToolAPI()

    api.register_all(
        create_application_tools()
    )

    result = api.execute(
        "app.which",
        sys.executable,
    )

    assert result.success
    assert result.value
    assert os.path.exists(
        result.value
    )


def test_app_launch_requires_approval():
    api = ToolAPI(
        safety=SafetyPolicy()
    )

    api.register_all(
        create_application_tools()
    )

    result = api.execute(
        "app.launch",
        sys.executable,
        "-c",
        "pass",
    )

    assert not result.success
    assert "approved" in result.error.lower()


def test_app_launch_can_be_approved():
    approvals = ApprovalStore()

    approvals.approve(
        "app.launch",
        once=True,
    )

    api = ToolAPI(
        safety=SafetyPolicy(
            approvals=approvals
        )
    )

    api.register_all(
        create_application_tools()
    )

    result = api.execute(
        "app.launch",
        sys.executable,
        "-c",
        "pass",
        wait=True,
    )

    assert result.success
    assert result.value["started"] is True
    assert result.value["completed"] is True
    assert result.value["returncode"] == 0