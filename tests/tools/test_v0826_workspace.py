from pathlib import Path

import pytest

from riya.tools.api import ToolAPI
from riya.tools.builtin.workspace import (
    WorkspaceTool,
    create_workspace_tools,
)
from riya.tools.registry import ToolRegistry
from riya.tools.safety import (
    ApprovalStore,
    RiskLevel,
    SafetyPolicy,
    is_dangerous,
    risk_of,
)
import riya.workspace.registry as registry


def setup_environment(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(
        registry,
        "RIYA_DIR",
        tmp_path / ".riya",
    )

    monkeypatch.setattr(
        registry,
        "REGISTRY_FILE",
        tmp_path
        / ".riya"
        / "workspaces.json",
    )


def test_workspace_tool_exists():
    tool = WorkspaceTool()

    assert tool is not None


def test_create_workspace_tools():
    tools = create_workspace_tools()

    assert len(tools) == 6

    assert [
        tool.name
        for tool in tools
    ] == [
        "workspace.current",
        "workspace.root",
        "workspace.list",
        "workspace.exists",
        "workspace.create",
        "workspace.open",
    ]


def test_all_tools_have_workspace_category():
    tools = create_workspace_tools()

    assert all(
        tool.metadata.category == "workspace"
        for tool in tools
    )


def test_workspace_create_is_dangerous():
    tools = create_workspace_tools()

    tool = next(
        tool
        for tool in tools
        if tool.name == "workspace.create"
    )

    assert (
        tool.metadata.risk
        == "dangerous"
    )

    assert (
        risk_of(tool)
        == RiskLevel.DANGEROUS
    )

    assert is_dangerous(tool)


def test_workspace_current_is_safe():
    tools = create_workspace_tools()

    tool = next(
        tool
        for tool in tools
        if tool.name == "workspace.current"
    )

    assert (
        risk_of(tool)
        == RiskLevel.SAFE
    )

    assert not is_dangerous(tool)


def test_workspace_root_is_safe():
    tools = create_workspace_tools()

    tool = next(
        tool
        for tool in tools
        if tool.name == "workspace.root"
    )

    assert (
        risk_of(tool)
        == RiskLevel.SAFE
    )


def test_workspace_list_is_safe():
    tools = create_workspace_tools()

    tool = next(
        tool
        for tool in tools
        if tool.name == "workspace.list"
    )

    assert (
        risk_of(tool)
        == RiskLevel.SAFE
    )


def test_workspace_exists_is_safe():
    tools = create_workspace_tools()

    tool = next(
        tool
        for tool in tools
        if tool.name == "workspace.exists"
    )

    assert (
        risk_of(tool)
        == RiskLevel.SAFE
    )


def test_workspace_open_is_low_risk():
    tools = create_workspace_tools()

    tool = next(
        tool
        for tool in tools
        if tool.name == "workspace.open"
    )

    assert (
        tool.metadata.risk
        == "low"
    )

    assert (
        risk_of(tool)
        == RiskLevel.LOW
    )


def test_current_without_workspace(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    workspace = WorkspaceTool()

    assert workspace.current() is None


def test_root_without_workspace(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    workspace = WorkspaceTool()

    assert workspace.root() is None


def test_list_without_workspaces(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    workspace = WorkspaceTool()

    assert workspace.list() == {}


def test_exists_missing_workspace(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    workspace = WorkspaceTool()

    assert not workspace.exists(
        "missing"
    )


def test_exists_rejects_empty_name(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    workspace = WorkspaceTool()

    with pytest.raises(ValueError):
        workspace.exists("")


def test_exists_rejects_non_string(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    workspace = WorkspaceTool()

    with pytest.raises(TypeError):
        workspace.exists(123)


def test_create_workspace(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    workspace = WorkspaceTool()

    root = tmp_path / "project"

    result = workspace.create(
        "project",
        str(root),
        description="Test project",
    )

    assert result["name"] == "project"
    assert result["path"] == str(root)
    assert result["description"] == "Test project"

    assert root.exists()
    assert root.is_dir()

    assert (
        root
        / ".riya-workspace.json"
    ).exists()


def test_create_workspace_structure(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    workspace = WorkspaceTool()

    root = tmp_path / "project"

    workspace.create(
        "project",
        str(root),
    )

    assert (
        root / "src"
    ).is_dir()

    assert (
        root / "tests"
    ).is_dir()

    assert (
        root / "data"
    ).is_dir()

    assert (
        root / ".riya"
    ).is_dir()

    assert (
        root
        / ".riya"
        / "packages"
    ).is_dir()


def test_create_workspace_with_metadata_and_config(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    workspace = WorkspaceTool()

    result = workspace.create(
        "project",
        str(tmp_path / "project"),
        metadata={
            "owner": "RIYA",
        },
        config={
            "language": "python",
        },
    )

    assert result["metadata"] == {
        "owner": "RIYA",
    }

    assert result["config"] == {
        "language": "python",
    }


def test_create_duplicate_workspace(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    workspace = WorkspaceTool()

    workspace.create(
        "project",
        str(tmp_path / "project"),
    )

    with pytest.raises(RuntimeError):
        workspace.create(
            "project",
            str(tmp_path / "other"),
        )


def test_list_workspaces(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    workspace = WorkspaceTool()

    workspace.create(
        "one",
        str(tmp_path / "one"),
    )

    workspace.create(
        "two",
        str(tmp_path / "two"),
    )

    result = workspace.list()

    assert "one" in result
    assert "two" in result

    assert result["one"]["name"] == "one"
    assert result["two"]["name"] == "two"


def test_exists_after_create(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    workspace = WorkspaceTool()

    workspace.create(
        "project",
        str(tmp_path / "project"),
    )

    assert workspace.exists(
        "project"
    )


def test_open_workspace(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    workspace = WorkspaceTool()

    workspace.create(
        "project",
        str(tmp_path / "project"),
    )

    result = workspace.open(
        "project"
    )

    assert result["name"] == "project"
    assert result["path"] == str(
        tmp_path / "project"
    )


def test_current_after_open(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    workspace = WorkspaceTool()

    workspace.create(
        "project",
        str(tmp_path / "project"),
    )

    workspace.open(
        "project"
    )

    current = workspace.current()

    assert current is not None
    assert current["name"] == "project"


def test_root_after_open(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    workspace = WorkspaceTool()

    root = tmp_path / "project"

    workspace.create(
        "project",
        str(root),
    )

    workspace.open(
        "project"
    )

    assert workspace.root() == str(root)


def test_open_missing_workspace(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    workspace = WorkspaceTool()

    with pytest.raises(RuntimeError):
        workspace.open(
            "missing"
        )


def test_open_missing_path(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    registry.register_workspace(
        "broken",
        str(tmp_path / "missing"),
    )

    workspace = WorkspaceTool()

    with pytest.raises(RuntimeError):
        workspace.open(
            "broken"
        )


def test_workspace_registers_with_tool_registry(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    registry_tools = ToolRegistry()

    registry_tools.register_all(
        create_workspace_tools()
    )

    assert registry_tools.count() == 6

    assert registry_tools.exists(
        "workspace.current"
    )

    assert registry_tools.exists(
        "workspace.create"
    )


def test_workspace_discovery_by_category(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    api = ToolAPI()

    api.register_all(
        create_workspace_tools()
    )

    results = api.find(
        category="workspace"
    )

    assert len(results) == 6


def test_workspace_discovery_by_capability(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    api = ToolAPI()

    api.register_all(
        create_workspace_tools()
    )

    results = api.find(
        capability="read"
    )

    names = {
        tool.name
        for tool in results
    }

    assert "workspace.current" in names
    assert "workspace.root" in names
    assert "workspace.list" in names
    assert "workspace.exists" in names


def test_workspace_current_through_api(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    api = ToolAPI()

    api.register_all(
        create_workspace_tools()
    )

    result = api.execute(
        "workspace.current"
    )

    assert result.success
    assert result.value is None


def test_workspace_exists_through_api(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    api = ToolAPI()

    api.register_all(
        create_workspace_tools()
    )

    result = api.execute(
        "workspace.exists",
        "missing",
    )

    assert result.success
    assert result.value is False


def test_workspace_create_requires_approval(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    api = ToolAPI(
        safety=SafetyPolicy()
    )

    api.register_all(
        create_workspace_tools()
    )

    result = api.execute(
        "workspace.create",
        "project",
        str(tmp_path / "project"),
    )

    assert not result.success
    assert "approved" in result.error.lower()


def test_workspace_create_can_be_approved(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    approvals = ApprovalStore()

    approvals.approve(
        "workspace.create",
        once=True,
    )

    api = ToolAPI(
        safety=SafetyPolicy(
            approvals=approvals,
        )
    )

    api.register_all(
        create_workspace_tools()
    )

    result = api.execute(
        "workspace.create",
        "project",
        str(tmp_path / "project"),
    )

    assert result.success
    assert result.value["name"] == "project"

    assert (
        tmp_path / "project"
    ).exists()


def test_workspace_open_through_api(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    workspace = WorkspaceTool()

    workspace.create(
        "project",
        str(tmp_path / "project"),
    )

    api = ToolAPI()

    api.register_all(
        create_workspace_tools()
    )

    result = api.execute(
        "workspace.open",
        "project",
    )

    assert result.success
    assert result.value["name"] == "project"


def test_workspace_create_rejects_invalid_path(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    workspace = WorkspaceTool()

    with pytest.raises(TypeError):
        workspace.create(
            "project",
            123,
        )


def test_workspace_create_rejects_empty_path(
    tmp_path,
    monkeypatch,
):
    setup_environment(
        tmp_path,
        monkeypatch,
    )

    workspace = WorkspaceTool()

    with pytest.raises(ValueError):
        workspace.create(
            "project",
            "",
        )