from riya.tools.definition import Tool
from riya.tools.safety import (
    ApprovalStore,
    SafetyPolicy,
)


def make_tool(name="dangerous_tool"):
    return Tool(
        name=name,
        description="Delete something.",
        handler=lambda: "ok",
        metadata={
            "risk": "dangerous",
        },
    )


# ============================================================
# STANDING APPROVAL
# ============================================================

def test_standing_approval():
    approvals = ApprovalStore()

    approvals.approve(
        "dangerous_tool"
    )

    assert approvals.is_approved(
        "dangerous_tool"
    )


def test_standing_approval_is_reusable():
    approvals = ApprovalStore()

    approvals.approve(
        "dangerous_tool"
    )

    assert approvals.consume(
        "dangerous_tool"
    )

    assert approvals.consume(
        "dangerous_tool"
    )

    assert approvals.is_approved(
        "dangerous_tool"
    )


# ============================================================
# ONE-SHOT APPROVAL
# ============================================================

def test_one_shot_approval():
    approvals = ApprovalStore()

    approvals.approve(
        "dangerous_tool",
        once=True,
    )

    assert approvals.is_approved(
        "dangerous_tool"
    )


def test_one_shot_approval_is_consumed():
    approvals = ApprovalStore()

    approvals.approve(
        "dangerous_tool",
        once=True,
    )

    assert approvals.consume(
        "dangerous_tool"
    )

    assert not approvals.is_approved(
        "dangerous_tool"
    )


def test_one_shot_approval_cannot_be_consumed_twice():
    approvals = ApprovalStore()

    approvals.approve(
        "dangerous_tool",
        once=True,
    )

    assert approvals.consume(
        "dangerous_tool"
    )

    assert not approvals.consume(
        "dangerous_tool"
    )


def test_multiple_one_shot_approvals():
    approvals = ApprovalStore()

    approvals.approve(
        "dangerous_tool",
        once=True,
    )

    approvals.approve(
        "dangerous_tool",
        once=True,
    )

    assert approvals.consume(
        "dangerous_tool"
    )

    assert approvals.is_approved(
        "dangerous_tool"
    )

    assert approvals.consume(
        "dangerous_tool"
    )

    assert not approvals.is_approved(
        "dangerous_tool"
    )


# ============================================================
# MISSING APPROVAL
# ============================================================

def test_missing_approval():
    approvals = ApprovalStore()

    assert not approvals.is_approved(
        "dangerous_tool"
    )

    assert not approvals.consume(
        "dangerous_tool"
    )


# ============================================================
# REVOKE
# ============================================================

def test_revoke_standing_approval():
    approvals = ApprovalStore()

    approvals.approve(
        "dangerous_tool"
    )

    assert approvals.revoke(
        "dangerous_tool"
    )

    assert not approvals.is_approved(
        "dangerous_tool"
    )


def test_revoke_one_shot_approval():
    approvals = ApprovalStore()

    approvals.approve(
        "dangerous_tool",
        once=True,
    )

    assert approvals.revoke(
        "dangerous_tool"
    )

    assert not approvals.is_approved(
        "dangerous_tool"
    )


def test_revoke_missing_approval():
    approvals = ApprovalStore()

    assert not approvals.revoke(
        "missing_tool"
    )


# ============================================================
# CLEAR
# ============================================================

def test_clear_approvals():
    approvals = ApprovalStore()

    approvals.approve(
        "tool_one"
    )

    approvals.approve(
        "tool_two",
        once=True,
    )

    removed = approvals.clear()

    assert removed == 2

    assert not approvals.is_approved(
        "tool_one"
    )

    assert not approvals.is_approved(
        "tool_two"
    )


def test_clear_empty_approvals():
    approvals = ApprovalStore()

    assert approvals.clear() == 0


# ============================================================
# CHAINING
# ============================================================

def test_approve_returns_store():
    approvals = ApprovalStore()

    result = approvals.approve(
        "dangerous_tool"
    )

    assert result is approvals


# ============================================================
# SAFETY POLICY
# ============================================================

def test_safety_policy_accepts_approval():
    approvals = ApprovalStore()

    approvals.approve(
        "dangerous_tool"
    )

    safety = SafetyPolicy(
        approvals=approvals
    )

    tool = make_tool()

    assert safety.permits(tool)


def test_safety_policy_rejects_unapproved_dangerous_tool():
    safety = SafetyPolicy()

    tool = make_tool()

    assert not safety.permits(tool)


def test_safety_policy_consumes_one_shot_approval():
    approvals = ApprovalStore()

    approvals.approve(
        "dangerous_tool",
        once=True,
    )

    safety = SafetyPolicy(
        approvals=approvals
    )

    tool = make_tool()

    assert safety.permits(tool)

    assert not safety.permits(tool)


def test_safety_policy_keeps_standing_approval():
    approvals = ApprovalStore()

    approvals.approve(
        "dangerous_tool"
    )

    safety = SafetyPolicy(
        approvals=approvals
    )

    tool = make_tool()

    assert safety.permits(tool)
    assert safety.permits(tool)


# ============================================================
# POLICY DENIAL DOES NOT CONSUME APPROVAL
# ============================================================

def test_denied_tool_does_not_consume_one_shot_approval():
    approvals = ApprovalStore()

    approvals.approve(
        "dangerous_tool",
        once=True,
    )

    from riya.tools.safety import PermissionPolicy

    permissions = PermissionPolicy(
        blocklist={"dangerous_tool"}
    )

    safety = SafetyPolicy(
        permissions=permissions,
        approvals=approvals,
    )

    tool = make_tool()

    assert not safety.permits(tool)

    # Approval should still exist because
    # permission denied the call first.
    assert approvals.is_approved(
        "dangerous_tool"
    )