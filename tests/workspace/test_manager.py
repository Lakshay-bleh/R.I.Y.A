from pathlib import Path

from riya.workspace import (
    Workspace,
    WorkspaceManager,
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


def test_create_workspace(
    tmp_path,
    monkeypatch,
):

    setup_environment(
        tmp_path,
        monkeypatch,
    )

    manager = WorkspaceManager()

    workspace = Workspace(
        name="test",
        path=str(
            tmp_path / "test"
        ),
    )

    success, message = (
        manager.create(workspace)
    )

    assert success
    assert (
        tmp_path / "test"
    ).exists()

    assert (
        tmp_path
        / "test"
        / ".riya-workspace.json"
    ).exists()


def test_create_workspace_directories(
    tmp_path,
    monkeypatch,
):

    setup_environment(
        tmp_path,
        monkeypatch,
    )

    manager = WorkspaceManager()

    manager.create(
        Workspace(
            name="test",
            path=str(
                tmp_path / "test"
            ),
        )
    )

    root = tmp_path / "test"

    assert (
        root / ".riya"
    ).is_dir()

    assert (
        root / "src"
    ).is_dir()

    assert (
        root / "tests"
    ).is_dir()

    assert (
        root / "data"
    ).is_dir()


def test_duplicate_workspace(
    tmp_path,
    monkeypatch,
):

    setup_environment(
        tmp_path,
        monkeypatch,
    )

    manager = WorkspaceManager()

    workspace = Workspace(
        name="test",
        path=str(
            tmp_path / "test"
        ),
    )

    first, _ = manager.create(
        workspace
    )

    second, message = manager.create(
        workspace
    )

    assert first
    assert not second
    assert "already exists" in message


def test_open_workspace(
    tmp_path,
    monkeypatch,
):

    setup_environment(
        tmp_path,
        monkeypatch,
    )

    manager = WorkspaceManager()

    manager.create(
        Workspace(
            name="test",
            path=str(
                tmp_path / "test"
            ),
        )
    )

    success, _ = manager.open(
        "test"
    )

    assert success

    current = manager.current()

    assert current is not None
    assert current.name == "test"


def test_close_workspace(
    tmp_path,
    monkeypatch,
):

    setup_environment(
        tmp_path,
        monkeypatch,
    )

    manager = WorkspaceManager()

    manager.create(
        Workspace(
            name="test",
            path=str(
                tmp_path / "test"
            ),
        )
    )

    manager.open("test")

    success, _ = manager.close()

    assert success
    assert manager.current() is None


def test_workspace_info(
    tmp_path,
    monkeypatch,
):

    setup_environment(
        tmp_path,
        monkeypatch,
    )

    manager = WorkspaceManager()

    manager.create(
        Workspace(
            name="test",
            path=str(
                tmp_path / "test"
            ),
            description="Test workspace",
        )
    )

    info = manager.info(
        "test"
    )

    assert info is not None
    assert info.name == "test"
    assert (
        info.description
        == "Test workspace"
    )


def test_list_workspaces(
    tmp_path,
    monkeypatch,
):

    setup_environment(
        tmp_path,
        monkeypatch,
    )

    manager = WorkspaceManager()

    manager.create(
        Workspace(
            name="one",
            path=str(
                tmp_path / "one"
            ),
        )
    )

    manager.create(
        Workspace(
            name="two",
            path=str(
                tmp_path / "two"
            ),
        )
    )

    workspaces = manager.list()

    assert "one" in workspaces
    assert "two" in workspaces


def test_workspace_exists(
    tmp_path,
    monkeypatch,
):

    setup_environment(
        tmp_path,
        monkeypatch,
    )

    manager = WorkspaceManager()

    manager.create(
        Workspace(
            name="test",
            path=str(
                tmp_path / "test"
            ),
        )
    )

    assert manager.exists(
        "test"
    )

    assert not manager.exists(
        "missing"
    )


def test_delete_workspace_registry_only(
    tmp_path,
    monkeypatch,
):

    setup_environment(
        tmp_path,
        monkeypatch,
    )

    manager = WorkspaceManager()

    manager.create(
        Workspace(
            name="test",
            path=str(
                tmp_path / "test"
            ),
        )
    )

    success, _ = manager.delete(
        "test"
    )

    assert success

    assert not manager.exists(
        "test"
    )

    assert (
        tmp_path / "test"
    ).exists()


def test_delete_workspace_with_files(
    tmp_path,
    monkeypatch,
):

    setup_environment(
        tmp_path,
        monkeypatch,
    )

    manager = WorkspaceManager()

    manager.create(
        Workspace(
            name="test",
            path=str(
                tmp_path / "test"
            ),
        )
    )

    success, _ = manager.delete(
        "test",
        remove_files=True,
    )

    assert success

    assert not (
        tmp_path / "test"
    ).exists()


def test_detect_workspace(
    tmp_path,
    monkeypatch,
):

    setup_environment(
        tmp_path,
        monkeypatch,
    )

    manager = WorkspaceManager()

    root = tmp_path / "test"

    manager.create(
        Workspace(
            name="test",
            path=str(root),
        )
    )

    nested = (
        root
        / "src"
        / "nested"
    )

    nested.mkdir(
        parents=True
    )

    detected = manager.detect(
        nested
    )

    assert detected is not None
    assert detected.name == "test"


def test_update_config(
    tmp_path,
    monkeypatch,
):

    setup_environment(
        tmp_path,
        monkeypatch,
    )

    manager = WorkspaceManager()

    manager.create(
        Workspace(
            name="test",
            path=str(
                tmp_path / "test"
            ),
        )
    )

    success, _ = (
        manager.update_config(
            "test",
            {
                "language": "python",
                "debug": True,
            },
        )
    )

    assert success

    info = manager.info(
        "test"
    )

    assert (
        info.config["language"]
        == "python"
    )

    assert (
        info.config["debug"]
        is True
    )