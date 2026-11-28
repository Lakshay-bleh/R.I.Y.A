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

    # os.waitpid takes a process handle on Windows, not a pid; psutil
    # waits (and reaps the child on POSIX) the same way on every OS.
    try:
        psutil.Process(result["pid"]).wait(timeout=10)
    except psutil.NoSuchProcess:
        pass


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

    assert len(tools) == 5

    names = [
        tool.name
        for tool in tools
    ]

    assert names == [
        "app.launch",
        "app.exists",
        "app.which",
        "app.open",
        "app.close",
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

    assert registry.count() == 5


def test_application_discovery():
    api = ToolAPI()

    api.register_all(
        create_application_tools()
    )

    results = api.find(
        category="application"
    )

    assert len(results) == 5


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


import subprocess
import time

import psutil


def _spawn_sleeper(marker: str):
    """A real short-lived subprocess with a distinctive, greppable
    command line, so close() can find it by name without depending on
    any specific real application being installed."""

    process = subprocess.Popen(
        [sys.executable, "-c", f"import time; time.sleep(30)  # {marker}"],
    )

    # Give the OS a moment to register the process before psutil looks
    # for it.
    time.sleep(0.2)

    return process


def test_close_terminates_a_matching_process():
    launcher = ApplicationLauncher()
    marker = "riya_test_close_marker_one"

    process = _spawn_sleeper(marker)

    try:
        result = launcher.close(marker)

        assert result["name"] == marker
        assert len(result["matched"]) == 1
        assert result["matched"][0]["pid"] == process.pid
        assert result["matched"][0]["terminated"] is True

        process.wait(timeout=5)

        assert not psutil.pid_exists(process.pid)

    finally:
        if process.poll() is None:
            process.kill()


def test_close_with_no_match_returns_empty_list():
    launcher = ApplicationLauncher()

    result = launcher.close("riya_application_that_does_not_exist_anywhere")

    assert result["matched"] == []


def test_close_does_not_affect_unrelated_processes():
    launcher = ApplicationLauncher()
    unrelated_marker = "riya_test_close_marker_unrelated"
    target_marker = "riya_test_close_marker_target"

    unrelated = _spawn_sleeper(unrelated_marker)
    target = _spawn_sleeper(target_marker)

    try:
        result = launcher.close(target_marker)

        assert len(result["matched"]) == 1
        assert result["matched"][0]["pid"] == target.pid

        target.wait(timeout=5)

        assert not psutil.pid_exists(target.pid)
        assert psutil.pid_exists(unrelated.pid)

    finally:
        for process in (unrelated, target):
            if process.poll() is None:
                process.kill()


def test_close_is_case_insensitive():
    launcher = ApplicationLauncher()
    marker = "riya_test_close_marker_case"

    process = _spawn_sleeper(marker)

    try:
        result = launcher.close(marker.upper())

        assert len(result["matched"]) == 1

        process.wait(timeout=5)

    finally:
        if process.poll() is None:
            process.kill()


def test_close_rejects_non_string_name():
    launcher = ApplicationLauncher()

    try:
        launcher.close(123)
        assert False, "expected TypeError"
    except TypeError:
        pass


def test_close_rejects_empty_name():
    launcher = ApplicationLauncher()

    try:
        launcher.close("")
        assert False, "expected ValueError"
    except ValueError:
        pass


def test_close_rejects_non_boolean_force():
    launcher = ApplicationLauncher()

    try:
        launcher.close("anything", force="yes")
        assert False, "expected TypeError"
    except TypeError:
        pass


def test_app_close_is_registered():
    tools = create_application_tools()
    names = {tool.name for tool in tools}

    assert "app.close" in names


def test_app_close_is_dangerous():
    tools = create_application_tools()
    close_tool = next(tool for tool in tools if tool.name == "app.close")

    assert is_dangerous(close_tool)


def test_app_close_has_a_real_input_schema():
    """Unlike the other application tools (which have no input_schema
    at all — see application.py's existing Tool(...) calls), app.close
    needs one: it is the tool the router most needs to constrain
    argument shape for, per the design spec."""

    tools = create_application_tools()
    close_tool = next(tool for tool in tools if tool.name == "app.close")

    assert close_tool.input_schema.get("type") == "object"
    assert "name" in close_tool.input_schema.get("properties", {})
    assert "name" in close_tool.input_schema.get("required", [])


def test_app_close_requires_approval():
    registry = ToolRegistry()
    tools = create_application_tools()

    for tool in tools:
        registry.register(tool)

    safety = SafetyPolicy(approvals=ApprovalStore())
    api = ToolAPI(registry=registry, safety=safety)

    marker = "riya_test_close_marker_approval"
    process = _spawn_sleeper(marker)

    try:
        result = api.execute("app.close", marker)

        assert not result.success
        assert "not been approved" in result.error

    finally:
        if process.poll() is None:
            process.kill()


def test_close_matches_cmdline_not_just_process_name():
    launcher = ApplicationLauncher()
    marker = "riya_test_close_marker_cmdline"

    process = _spawn_sleeper(marker)

    try:
        # The OS process name for a `python -c "..."` subprocess is
        # just the interpreter ("python3"), not anything from the -c
        # script — proving close() must be matching cmdline, not name,
        # to find this process at all.
        assert marker not in psutil.Process(process.pid).name()

        result = launcher.close(marker)

        assert len(result["matched"]) == 1
        assert result["matched"][0]["pid"] == process.pid

        process.wait(timeout=5)

    finally:
        if process.poll() is None:
            process.kill()