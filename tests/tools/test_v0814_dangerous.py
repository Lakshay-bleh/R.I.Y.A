from riya.tools.definition import Tool
from riya.tools.safety import (
    RiskLevel,
    risk_of,
    is_dangerous,
)


def make_tool(
    name="test_tool",
    description="A harmless test tool.",
    metadata=None,
):
    return Tool(
        name=name,
        description=description,
        handler=lambda: "ok",
        metadata=metadata or {},
    )


# ============================================================
# EXPLICIT RISK
# ============================================================

def test_explicit_safe_risk():
    tool = make_tool(
        metadata={"risk": "safe"}
    )

    assert risk_of(tool) == RiskLevel.SAFE
    assert not is_dangerous(tool)


def test_explicit_low_risk():
    tool = make_tool(
        metadata={"risk": "low"}
    )

    assert risk_of(tool) == RiskLevel.LOW
    assert not is_dangerous(tool)


def test_explicit_moderate_risk():
    tool = make_tool(
        metadata={"risk": "moderate"}
    )

    assert risk_of(tool) == RiskLevel.MODERATE
    assert not is_dangerous(tool)


def test_explicit_dangerous_risk():
    tool = make_tool(
        metadata={"risk": "dangerous"}
    )

    assert risk_of(tool) == RiskLevel.DANGEROUS
    assert is_dangerous(tool)


# ============================================================
# DANGEROUS CAPABILITIES
# ============================================================

def test_delete_capability_is_dangerous():
    tool = make_tool(
        metadata={
            "capabilities": ["delete"]
        }
    )

    assert risk_of(tool) == RiskLevel.DANGEROUS
    assert is_dangerous(tool)


def test_execute_capability_is_dangerous():
    tool = make_tool(
        metadata={
            "capabilities": ["execute"]
        }
    )

    assert is_dangerous(tool)


def test_install_capability_is_dangerous():
    tool = make_tool(
        metadata={
            "capabilities": ["install"]
        }
    )

    assert is_dangerous(tool)


def test_kill_capability_is_dangerous():
    tool = make_tool(
        metadata={
            "capabilities": ["kill"]
        }
    )

    assert is_dangerous(tool)


def test_network_capability_is_dangerous():
    tool = make_tool(
        metadata={
            "capabilities": ["network"]
        }
    )

    assert is_dangerous(tool)


def test_shell_capability_is_dangerous():
    tool = make_tool(
        metadata={
            "capabilities": ["shell"]
        }
    )

    assert is_dangerous(tool)


def test_sudo_capability_is_dangerous():
    tool = make_tool(
        metadata={
            "capabilities": ["sudo"]
        }
    )

    assert is_dangerous(tool)


def test_write_capability_is_dangerous():
    tool = make_tool(
        metadata={
            "capabilities": ["write"]
        }
    )

    assert is_dangerous(tool)


# ============================================================
# SAFE CAPABILITIES
# ============================================================

def test_read_only_tool_is_safe():
    tool = make_tool(
        metadata={
            "capabilities": ["read"]
        }
    )

    assert risk_of(tool) == RiskLevel.SAFE
    assert not is_dangerous(tool)


def test_read_list_inspect_tool_is_safe():
    tool = make_tool(
        metadata={
            "capabilities": [
                "read",
                "list",
                "inspect",
            ]
        }
    )

    assert risk_of(tool) == RiskLevel.SAFE
    assert not is_dangerous(tool)


# ============================================================
# KEYWORD DETECTION
# ============================================================

def test_delete_keyword_is_dangerous():
    tool = make_tool(
        name="delete_file"
    )

    assert is_dangerous(tool)


def test_destroy_keyword_is_dangerous():
    tool = make_tool(
        name="destroy_data"
    )

    assert is_dangerous(tool)


def test_format_keyword_is_dangerous():
    tool = make_tool(
        name="format_disk"
    )

    assert is_dangerous(tool)


def test_kill_keyword_is_dangerous():
    tool = make_tool(
        name="kill_process"
    )

    assert is_dangerous(tool)


def test_shutdown_keyword_is_dangerous():
    tool = make_tool(
        name="shutdown_system"
    )

    assert is_dangerous(tool)


def test_sudo_keyword_is_dangerous():
    tool = make_tool(
        name="sudo_command"
    )

    assert is_dangerous(tool)


def test_wipe_keyword_is_dangerous():
    tool = make_tool(
        name="wipe_drive"
    )

    assert is_dangerous(tool)


def test_dangerous_description_is_detected():
    tool = make_tool(
        description="This tool can delete files."
    )

    assert is_dangerous(tool)


# ============================================================
# DEFAULT RISK
# ============================================================

def test_unknown_tool_defaults_to_moderate():
    tool = make_tool()

    assert risk_of(tool) == RiskLevel.MODERATE
    assert not is_dangerous(tool)


# ============================================================
# EXPLICIT RISK OVERRIDES INFERENCE
# ============================================================

def test_explicit_safe_risk_overrides_dangerous_wording():
    tool = make_tool(
        name="delete_file",
        metadata={
            "risk": "safe"
        },
    )

    assert risk_of(tool) == RiskLevel.SAFE
    assert not is_dangerous(tool)


def test_explicit_low_risk_overrides_dangerous_wording():
    tool = make_tool(
        name="delete_file",
        metadata={
            "risk": "low"
        },
    )

    assert risk_of(tool) == RiskLevel.LOW
    assert not is_dangerous(tool)


def test_explicit_moderate_risk_overrides_dangerous_capability():
    tool = make_tool(
        metadata={
            "risk": "moderate",
            "capabilities": ["delete"],
        }
    )

    assert risk_of(tool) == RiskLevel.MODERATE
    assert not is_dangerous(tool)


# ============================================================
# CASE HANDLING
# ============================================================

def test_risk_is_case_insensitive():
    tool = make_tool(
        metadata={
            "risk": "DANGEROUS"
        }
    )

    assert risk_of(tool) == RiskLevel.DANGEROUS


def test_capability_detection_is_case_insensitive():
    tool = make_tool(
        metadata={
            "capabilities": ["DELETE"]
        }
    )

    assert is_dangerous(tool)


# ============================================================
# MULTIPLE CAPABILITIES
# ============================================================

def test_one_dangerous_capability_is_enough():
    tool = make_tool(
        metadata={
            "capabilities": [
                "read",
                "list",
                "delete",
            ]
        }
    )

    assert is_dangerous(tool)


def test_only_safe_capabilities_remain_safe():
    tool = make_tool(
        metadata={
            "capabilities": [
                "read",
                "list",
                "inspect",
            ]
        }
    )

    assert not is_dangerous(tool)