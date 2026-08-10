from riya.workspace.api import (
    Workspace,
    validate_workspace,
)


def test_workspace_creation():

    workspace = Workspace(
        name="test",
        path="/tmp/test",
    )

    assert workspace.name == "test"
    assert workspace.path == "/tmp/test"


def test_workspace_validation():

    workspace = Workspace(
        name="test",
        path="/tmp/test",
    )

    assert validate_workspace(
        workspace
    ) == []


def test_invalid_workspace():

    errors = validate_workspace(
        "invalid"
    )

    assert errors


def test_empty_name():

    workspace = Workspace(
        name="",
        path="/tmp/test",
    )

    errors = validate_workspace(
        workspace
    )

    assert errors


def test_empty_path():

    workspace = Workspace(
        name="test",
        path="",
    )

    errors = validate_workspace(
        workspace
    )

    assert errors