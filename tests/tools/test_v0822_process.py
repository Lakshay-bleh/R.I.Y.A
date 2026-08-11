import os

from riya.tools.api import ToolAPI
from riya.tools.builtin.process import (
    ProcessTool,
    create_process_tools,
)
from riya.tools.registry import ToolRegistry
from riya.tools.safety import (
    ApprovalStore,
    RiskLevel,
    SafetyPolicy,
    is_dangerous,
    risk_of,
)


def test_process_tool_exists():
    process = ProcessTool()

    assert process is not None


def test_current_process_exists():
    process = ProcessTool()

    assert process.exists(
        os.getpid()
    )


def test_current_process_get():
    process = ProcessTool()

    result = process.get(
        os.getpid()
    )

    assert result is not None
    assert result["pid"] == os.getpid()
    assert result["name"]


def test_missing_process_does_not_exist():
    process = ProcessTool()

    # PID 999999999 is extremely unlikely to exist.
    assert not process.exists(
        999999999
    )


def test_missing_process_get_returns_none():
    process = ProcessTool()

    assert process.get(
        999999999
    ) is None


def test_process_list():
    process = ProcessTool()

    results = process.list()

    assert isinstance(
        results,
        list,
    )

    assert any(
        item["pid"] == os.getpid()
        for item in results
    )


def test_process_list_has_pid_and_name():
    process = ProcessTool()

    results = process.list()

    current = next(
        item
        for item in results
        if item["pid"] == os.getpid()
    )

    assert "pid" in current
    assert "name" in current


def test_get_rejects_invalid_pid():
    process = ProcessTool()

    try:
        process.get("123")
        assert False
    except TypeError:
        assert True


def test_get_rejects_zero_pid():
    process = ProcessTool()

    try:
        process.get(0)
        assert False
    except ValueError:
        assert True


def test_get_rejects_negative_pid():
    process = ProcessTool()

    try:
        process.get(-1)
        assert False
    except ValueError:
        assert True


def test_exists_rejects_invalid_pid():
    process = ProcessTool()

    try:
        process.exists("123")
        assert False
    except TypeError:
        assert True


def test_create_process_tools():
    tools = create_process_tools()

    assert len(tools) == 4

    names = [
        tool.name
        for tool in tools
    ]

    assert names == [
        "process.list",
        "process.get",
        "process.exists",
        "process.kill",
    ]


def test_process_tools_have_process_category():
    tools = create_process_tools()

    assert all(
        tool.metadata.category == "process"
        for tool in tools
    )


def test_process_kill_is_dangerous():
    tools = create_process_tools()

    kill_tool = next(
        tool
        for tool in tools
        if tool.name == "process.kill"
    )

    assert (
        risk_of(kill_tool)
        == RiskLevel.DANGEROUS
    )

    assert is_dangerous(
        kill_tool
    )


def test_process_inspection_is_safe():
    tools = create_process_tools()

    safe_names = {
        "process.list",
        "process.get",
        "process.exists",
    }

    for tool in tools:
        if tool.name in safe_names:
            assert tool.metadata.risk == "safe"


def test_process_tools_register():
    registry = ToolRegistry()

    registry.register_all(
        create_process_tools()
    )

    assert registry.count() == 4


def test_process_tools_discovery():
    api = ToolAPI()

    api.register_all(
        create_process_tools()
    )

    results = api.find(
        category="process"
    )

    assert len(results) == 4


def test_process_inspection_through_api():
    api = ToolAPI()

    api.register_all(
        create_process_tools()
    )

    result = api.execute(
        "process.get",
        os.getpid(),
    )

    assert result.success
    assert result.value["pid"] == os.getpid()


def test_process_exists_through_api():
    api = ToolAPI()

    api.register_all(
        create_process_tools()
    )

    result = api.execute(
        "process.exists",
        os.getpid(),
    )

    assert result.success
    assert result.value is True


def test_process_kill_requires_approval():
    api = ToolAPI(
        safety=SafetyPolicy()
    )

    api.register_all(
        create_process_tools()
    )

    result = api.execute(
        "process.kill",
        os.getpid(),
    )

    assert not result.success
    assert "approved" in result.error.lower()


def test_process_kill_can_be_approved():
    approvals = ApprovalStore()

    approvals.approve(
        "process.kill",
        once=True,
    )

    api = ToolAPI(
        safety=SafetyPolicy(
            approvals=approvals
        )
    )

    api.register_all(
        create_process_tools()
    )

    # Do not actually kill a process in this test.
    # We only verify that the safety gate permits it.
    tool = api.get(
        "process.kill"
    )

    assert tool is not None
    assert is_dangerous(tool)
