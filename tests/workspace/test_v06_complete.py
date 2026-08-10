from pathlib import Path

import pytest

from riya.workspace import (
    Workspace,
    WorkspaceManager,
    validate_workspace,
)


@pytest.fixture
def manager(tmp_path, monkeypatch):
    import riya.workspace.manager as manager_module
    import riya.workspace.registry as registry_module

    workspace_dir = tmp_path / "workspaces"
    registry_file = tmp_path / "workspaces.json"

    monkeypatch.setattr(
        manager_module,
        "WORKSPACE_DIR",
        workspace_dir,
    )

    monkeypatch.setattr(
        registry_module,
        "WORKSPACE_DIR",
        workspace_dir,
    )

    monkeypatch.setattr(
        registry_module,
        "REGISTRY_FILE",
        registry_file,
    )

    workspace_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    return WorkspaceManager()


def make_workspace(tmp_path, name="test-project"):
    return Workspace(
        name=name,
        path=str(
            tmp_path / name
        ),
        description="Test workspace",
        metadata={
            "author": "RIYA",
        },
        config={
            "mode": "development",
        },
    )


# ============================================================
# API
# ============================================================

def test_workspace_validation():

    workspace = Workspace(
        name="test",
        path="/tmp/test",
    )

    assert validate_workspace(
        workspace
    ) == []


def test_invalid_workspace_validation():

    workspace = Workspace(
        name="",
        path="",
    )

    errors = validate_workspace(
        workspace
    )

    assert errors


# ============================================================
# Creation
# ============================================================

def test_create_workspace(
    manager,
    tmp_path,
):

    workspace = make_workspace(
        tmp_path
    )

    success, message = manager.create(
        workspace
    )

    assert success
    assert message

    assert manager.exists(
        "test-project"
    )

    assert workspace.root.exists()
    assert workspace.root.is_dir()


# ============================================================
# Standard structure
# ============================================================

def test_workspace_structure(
    manager,
    tmp_path,
):

    workspace = make_workspace(
        tmp_path
    )

    success, _ = manager.create(
        workspace
    )

    assert success

    root = workspace.root

    assert (root / ".riya").is_dir()
    assert (root / "src").is_dir()
    assert (root / "tests").is_dir()
    assert (root / "data").is_dir()


# ============================================================
# Workspace metadata file
# ============================================================

def test_workspace_metadata_file(
    manager,
    tmp_path,
):

    workspace = make_workspace(
        tmp_path
    )

    manager.create(
        workspace
    )

    metadata_file = (
        workspace.root
        / ".riya-workspace.json"
    )

    assert metadata_file.exists()
    assert metadata_file.is_file()


# ============================================================
# Duplicate creation
# ============================================================

def test_duplicate_workspace(
    manager,
    tmp_path,
):

    workspace = make_workspace(
        tmp_path
    )

    first, _ = manager.create(
        workspace
    )

    second, message = manager.create(
        workspace
    )

    assert first
    assert not second
    assert message


# ============================================================
# Info
# ============================================================

def test_workspace_info(
    manager,
    tmp_path,
):

    workspace = make_workspace(
        tmp_path
    )

    manager.create(
        workspace
    )

    info = manager.info(
        "test-project"
    )

    assert info is not None
    assert info.name == "test-project"
    assert info.description == "Test workspace"
    assert info.metadata["author"] == "RIYA"
    assert info.config["mode"] == "development"


# ============================================================
# List
# ============================================================

def test_workspace_list(
    manager,
    tmp_path,
):

    manager.create(
        make_workspace(
            tmp_path,
            "one",
        )
    )

    manager.create(
        make_workspace(
            tmp_path,
            "two",
        )
    )

    workspaces = manager.list()

    assert "one" in workspaces
    assert "two" in workspaces


# ============================================================
# Open
# ============================================================

def test_open_workspace(
    manager,
    tmp_path,
):

    manager.create(
        make_workspace(
            tmp_path
        )
    )

    success, message = manager.open(
        "test-project"
    )

    assert success
    assert message

    current = manager.current()

    assert current is not None
    assert current.name == "test-project"


# ============================================================
# Current workspace
# ============================================================

def test_current_workspace(
    manager,
    tmp_path,
):

    manager.create(
        make_workspace(
            tmp_path
        )
    )

    assert manager.current() is None

    manager.open(
        "test-project"
    )

    current = manager.current()

    assert current is not None
    assert current.name == "test-project"


# ============================================================
# Close
# ============================================================

def test_close_workspace(
    manager,
    tmp_path,
):

    manager.create(
        make_workspace(
            tmp_path
        )
    )

    manager.open(
        "test-project"
    )

    success, message = manager.close()

    assert success
    assert message

    assert manager.current() is None


# ============================================================
# Open missing workspace
# ============================================================

def test_open_missing_workspace(
    manager,
):

    success, message = manager.open(
        "does-not-exist"
    )

    assert not success
    assert message


# ============================================================
# Delete
# ============================================================

def test_delete_workspace(
    manager,
    tmp_path,
):

    workspace = make_workspace(
        tmp_path
    )

    manager.create(
        workspace
    )

    assert workspace.root.exists()

    success, message = manager.delete(
        "test-project",
        remove_files=True,
    )

    assert success
    assert message

    assert not manager.exists(
        "test-project"
    )

    assert not workspace.root.exists()


# ============================================================
# Delete without removing files
# ============================================================

def test_delete_without_files(
    manager,
    tmp_path,
):

    workspace = make_workspace(
        tmp_path
    )

    manager.create(
        workspace
    )

    success, _ = manager.delete(
        "test-project"
    )

    assert success

    assert not manager.exists(
        "test-project"
    )

    # Registry deletion does not remove physical files
    # unless remove_files=True.
    assert workspace.root.exists()


# ============================================================
# Detection
# ============================================================

def test_workspace_detection(
    manager,
    tmp_path,
):

    workspace = make_workspace(
        tmp_path
    )

    manager.create(
        workspace
    )

    nested = (
        workspace.root
        / "src"
        / "example.py"
    )

    nested.write_text(
        "print('hello')"
    )

    detected = manager.detect(
        nested
    )

    assert detected is not None
    assert detected.name == "test-project"


# ============================================================
# Detection outside workspace
# ============================================================

def test_workspace_detection_outside(
    manager,
    tmp_path,
):

    workspace = make_workspace(
        tmp_path
    )

    manager.create(
        workspace
    )

    outside = (
        tmp_path
        / "outside"
    )

    outside.mkdir()

    detected = manager.detect(
        outside
    )

    assert detected is None


# ============================================================
# Configuration
# ============================================================

def test_update_config(
    manager,
    tmp_path,
):

    manager.create(
        make_workspace(
            tmp_path
        )
    )

    success, message = manager.update_config(
        "test-project",
        {
            "mode": "production",
            "debug": False,
        },
    )

    assert success
    assert message

    info = manager.info(
        "test-project"
    )

    assert info.config["mode"] == "production"
    assert info.config["debug"] is False


# ============================================================
# Invalid configuration
# ============================================================

def test_invalid_config(
    manager,
    tmp_path,
):

    manager.create(
        make_workspace(
            tmp_path
        )
    )

    success, message = manager.update_config(
        "test-project",
        "invalid",
    )

    assert not success
    assert message


# ============================================================
# Complete lifecycle
# ============================================================

def test_complete_workspace_lifecycle(
    manager,
    tmp_path,
):

    workspace = make_workspace(
        tmp_path,
        "lifecycle",
    )

    # CREATE
    success, _ = manager.create(
        workspace
    )

    assert success
    assert manager.exists(
        "lifecycle"
    )

    # INFO
    info = manager.info(
        "lifecycle"
    )

    assert info is not None
    assert info.name == "lifecycle"

    # DETECT
    detected = manager.detect(
        workspace.root / "src"
    )

    assert detected is not None
    assert detected.name == "lifecycle"

    # OPEN
    success, _ = manager.open(
        "lifecycle"
    )

    assert success

    current = manager.current()

    assert current is not None
    assert current.name == "lifecycle"

    # CLOSE
    success, _ = manager.close()

    assert success
    assert manager.current() is None

    # DELETE
    success, _ = manager.delete(
        "lifecycle",
        remove_files=True,
    )

    assert success

    assert not manager.exists(
        "lifecycle"
    )

    assert not workspace.root.exists()