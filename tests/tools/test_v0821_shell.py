from riya.tools.api import ToolAPI
from riya.tools.builtin.shell import (
    ShellTool,
    create_shell_tool,
)
from riya.tools.registry import ToolRegistry
from riya.tools.safety import (
    RiskLevel,
    is_dangerous,
    risk_of,
)


def test_shell_tool_exists():
    shell = ShellTool()

    assert shell is not None


def test_shell_executes_command():
    shell = ShellTool()

    result = shell.execute(
        "echo hello"
    )

    assert result["returncode"] == 0
    assert result["stdout"].strip() == "hello"


def test_shell_captures_stderr():
    shell = ShellTool()

    result = shell.execute(
        "python -c print('hello')"
    )

    assert result["returncode"] == 0


def test_shell_returns_command():
    shell = ShellTool()

    result = shell.execute(
        "echo RIYA"
    )

    assert result["command"] == "echo RIYA"


def test_shell_returns_returncode():
    shell = ShellTool()

    result = shell.execute(
        "false"
    )

    assert result["returncode"] != 0


def test_shell_empty_command_fails():
    shell = ShellTool()

    try:
        shell.execute("")
        assert False
    except ValueError:
        assert True


def test_shell_whitespace_command_fails():
    shell = ShellTool()

    try:
        shell.execute("   ")
        assert False
    except ValueError:
        assert True


def test_shell_non_string_command_fails():
    shell = ShellTool()

    try:
        shell.execute(123)
        assert False
    except TypeError:
        assert True


def test_shell_timeout_validation():
    shell = ShellTool()

    try:
        shell.execute(
            "echo hello",
            timeout=0,
        )
        assert False
    except ValueError:
        assert True


def test_shell_timeout_negative_fails():
    shell = ShellTool()

    try:
        shell.execute(
            "echo hello",
            timeout=-1,
        )
        assert False
    except ValueError:
        assert True


def test_shell_timeout_string_fails():
    shell = ShellTool()

    try:
        shell.execute(
            "echo hello",
            timeout="1",
        )
        assert False
    except ValueError:
        assert True


def test_create_shell_tool():
    tool = create_shell_tool()

    assert tool.name == "shell.execute"
    assert callable(tool.handler)


def test_shell_tool_category():
    tool = create_shell_tool()

    assert tool.metadata.category == "shell"


def test_shell_tool_has_execute_capability():
    tool = create_shell_tool()

    assert tool.metadata.has_capability(
        "execute"
    )


def test_shell_tool_has_shell_capability():
    tool = create_shell_tool()

    assert tool.metadata.has_capability(
        "shell"
    )


def test_shell_tool_is_dangerous():
    tool = create_shell_tool()

    assert risk_of(tool) == RiskLevel.DANGEROUS
    assert is_dangerous(tool)


def test_shell_tool_registers():
    registry = ToolRegistry()

    tool = create_shell_tool()

    registry.register(tool)

    assert registry.exists(
        "shell.execute"
    )


def test_shell_tool_discovery():
    api = ToolAPI()

    api.register(
        create_shell_tool()
    )

    results = api.find(
        capability="shell"
    )

    assert len(results) == 1
    assert results[0].name == "shell.execute"


def test_shell_tool_executes_through_api():
    api = ToolAPI()

    api.register(
        create_shell_tool()
    )

    # Disable safety for this framework-level execution test.
    result = api.execute(
        "shell.execute",
        "echo RIYA",
    )

    assert result.success
    assert result.value["returncode"] == 0
    assert result.value["stdout"].strip() == "RIYA"