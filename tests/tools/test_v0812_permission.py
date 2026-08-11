from riya.tools.definition import Tool
from riya.tools.safety import (
    PermissionPolicy,
    RiskLevel,
)


def make_tool(name="test_tool"):
    return Tool(
        name=name,
        description="A test tool.",
        handler=lambda: "ok",
        metadata={
            "risk": "safe",
        },
    )


def test_allow_by_default_permits_unknown_tool():
    policy = PermissionPolicy()

    tool = make_tool()

    assert policy.permits(tool)


def test_blocklist_denies_tool():
    policy = PermissionPolicy(
        blocklist={"test_tool"}
    )

    tool = make_tool()

    assert not policy.permits(tool)

    reason = policy.reason(tool)

    assert reason is not None
    assert "denied" in reason.lower()


def test_allow_removes_from_blocklist():
    policy = PermissionPolicy(
        blocklist={"test_tool"}
    )

    policy.allow("test_tool")

    assert "test_tool" in policy.allowlist
    assert "test_tool" not in policy.blocklist

    assert policy.permits(
        make_tool()
    )


def test_deny_removes_from_allowlist():
    policy = PermissionPolicy(
        allowlist={"test_tool"},
        allow_by_default=False,
    )

    policy.deny("test_tool")

    assert "test_tool" in policy.blocklist
    assert "test_tool" not in policy.allowlist

    assert not policy.permits(
        make_tool()
    )


def test_deny_beats_allow():
    policy = PermissionPolicy(
        allowlist={"test_tool"},
        blocklist={"test_tool"},
    )

    tool = make_tool()

    assert not policy.permits(tool)


def test_allowlist_mode_denies_unknown_tool():
    policy = PermissionPolicy(
        allow_by_default=False
    )

    tool = make_tool()

    assert not policy.permits(tool)

    reason = policy.reason(tool)

    assert reason is not None
    assert "allowlist" in reason.lower()


def test_allowlist_mode_allows_listed_tool():
    policy = PermissionPolicy(
        allowlist={"test_tool"},
        allow_by_default=False,
    )

    tool = make_tool()

    assert policy.permits(tool)


def test_max_risk_blocks_dangerous_tool():
    tool = Tool(
        name="dangerous_tool",
        description="Dangerous test.",
        handler=lambda: "ok",
        metadata={
            "risk": "dangerous",
        },
    )

    policy = PermissionPolicy(
        max_risk=RiskLevel.SAFE
    )

    assert not policy.permits(tool)


def test_max_risk_allows_safe_tool():
    tool = make_tool()

    policy = PermissionPolicy(
        max_risk=RiskLevel.SAFE
    )

    assert policy.permits(tool)


def test_max_risk_allows_moderate_when_configured():
    tool = Tool(
        name="moderate_tool",
        description="Moderate test.",
        handler=lambda: "ok",
        metadata={
            "risk": "moderate",
        },
    )

    policy = PermissionPolicy(
        max_risk=RiskLevel.MODERATE
    )

    assert policy.permits(tool)


def test_allow_returns_policy():
    policy = PermissionPolicy()

    result = policy.allow(
        "test_tool"
    )

    assert result is policy


def test_deny_returns_policy():
    policy = PermissionPolicy()

    result = policy.deny(
        "test_tool"
    )

    assert result is policy


def test_remove_allow():
    policy = PermissionPolicy(
        allowlist={"test_tool"}
    )

    assert policy.remove_allow(
        "test_tool"
    )

    assert "test_tool" not in (
        policy.allowlist
    )


def test_remove_allow_missing():
    policy = PermissionPolicy()

    assert not policy.remove_allow(
        "missing"
    )


def test_remove_deny():
    policy = PermissionPolicy(
        blocklist={"test_tool"}
    )

    assert policy.remove_deny(
        "test_tool"
    )

    assert "test_tool" not in (
        policy.blocklist
    )


def test_remove_deny_missing():
    policy = PermissionPolicy()

    assert not policy.remove_deny(
        "missing"
    )


def test_non_string_allow_name_fails():
    policy = PermissionPolicy()

    try:
        policy.allow(123)
        assert False
    except TypeError:
        assert True


def test_empty_allow_name_fails():
    policy = PermissionPolicy()

    try:
        policy.allow("")
        assert False
    except ValueError:
        assert True


def test_non_string_deny_name_fails():
    policy = PermissionPolicy()

    try:
        policy.deny(123)
        assert False
    except TypeError:
        assert True


def test_empty_deny_name_fails():
    policy = PermissionPolicy()

    try:
        policy.deny("")
        assert False
    except ValueError:
        assert True


def test_policy_contains_allowlisted_tool():
    policy = PermissionPolicy(
        allowlist={"test_tool"}
    )

    assert "test_tool" in policy


def test_policy_contains_blocklisted_tool():
    policy = PermissionPolicy(
        blocklist={"test_tool"}
    )

    assert "test_tool" in policy


def test_policy_does_not_contain_unknown_tool():
    policy = PermissionPolicy()

    assert "unknown" not in policy