from riya.tools.definition import Tool
from riya.tools.safety import (
    ApprovalStore,
    PermissionPolicy,
    SafetyPolicy,
)


def make_dangerous_tool(name="delete_file"):
    return Tool(
        name=name,
        description="Delete a file.",
        handler=lambda: "deleted",
        metadata={
            "risk": "dangerous",
        },
    )


# ============================================================
# CONFIRMATION ACCEPTED
# ============================================================

def test_confirmation_allows_dangerous_tool():
    calls = []

    def confirm(tool):
        calls.append(tool.name)
        return True

    safety = SafetyPolicy(
        confirm=confirm
    )

    tool = make_dangerous_tool()

    assert safety.permits(tool)

    assert calls == [
        "delete_file"
    ]


# ============================================================
# CONFIRMATION DECLINED
# ============================================================

def test_confirmation_denies_dangerous_tool():
    calls = []

    def confirm(tool):
        calls.append(tool.name)
        return False

    safety = SafetyPolicy(
        confirm=confirm
    )

    tool = make_dangerous_tool()

    assert not safety.permits(tool)

    assert calls == [
        "delete_file"
    ]


def test_declined_confirmation_returns_reason():
    def confirm(tool):
        return False

    safety = SafetyPolicy(
        confirm=confirm
    )

    tool = make_dangerous_tool()

    reason = safety.check(tool)

    assert reason is not None
    assert "declined" in reason.lower()


# ============================================================
# CONFIRMATION RECEIVES TOOL
# ============================================================

def test_confirmation_receives_actual_tool():
    received = []

    def confirm(tool):
        received.append(tool)
        return True

    safety = SafetyPolicy(
        confirm=confirm
    )

    tool = make_dangerous_tool()

    safety.permits(tool)

    assert received == [tool]


# ============================================================
# CONFIRMATION IS NOT REQUIRED FOR SAFE TOOLS
# ============================================================

def test_safe_tool_does_not_require_confirmation():
    calls = []

    def confirm(tool):
        calls.append(tool.name)
        return False

    tool = Tool(
        name="read_file",
        description="Read a file.",
        handler=lambda: "data",
        metadata={
            "risk": "safe",
        },
    )

    safety = SafetyPolicy(
        confirm=confirm
    )

    assert safety.permits(tool)

    assert calls == []


# ============================================================
# APPROVAL BYPASSES CONFIRMATION
# ============================================================

def test_standing_approval_bypasses_confirmation():
    calls = []

    def confirm(tool):
        calls.append(tool.name)
        return False

    approvals = ApprovalStore()

    approvals.approve(
        "delete_file"
    )

    safety = SafetyPolicy(
        approvals=approvals,
        confirm=confirm,
    )

    tool = make_dangerous_tool()

    assert safety.permits(tool)

    assert calls == []


def test_one_shot_approval_bypasses_confirmation():
    calls = []

    def confirm(tool):
        calls.append(tool.name)
        return False

    approvals = ApprovalStore()

    approvals.approve(
        "delete_file",
        once=True,
    )

    safety = SafetyPolicy(
        approvals=approvals,
        confirm=confirm,
    )

    tool = make_dangerous_tool()

    assert safety.permits(tool)

    assert calls == []


# ============================================================
# CONFIRMATION EXCEPTION
# ============================================================

def test_confirmation_exception_denies_tool():
    def confirm(tool):
        raise RuntimeError(
            "confirmation system failed"
        )

    safety = SafetyPolicy(
        confirm=confirm
    )

    tool = make_dangerous_tool()

    assert not safety.permits(tool)


def test_confirmation_exception_contains_error():
    def confirm(tool):
        raise RuntimeError(
            "confirmation system failed"
        )

    safety = SafetyPolicy(
        confirm=confirm
    )

    tool = make_dangerous_tool()

    reason = safety.check(tool)

    assert reason is not None
    assert "confirmation" in reason.lower()
    assert "failed" in reason.lower()


# ============================================================
# NO CONFIRMATION CALLBACK
# ============================================================

def test_dangerous_tool_without_approval_or_confirmation_denied():
    safety = SafetyPolicy()

    tool = make_dangerous_tool()

    assert not safety.permits(tool)


def test_no_confirmation_reason_mentions_approval():
    safety = SafetyPolicy()

    tool = make_dangerous_tool()

    reason = safety.check(tool)

    assert reason is not None
    assert "approved" in reason.lower()


# ============================================================
# PERMISSION DENIAL HAPPENS BEFORE CONFIRMATION
# ============================================================

def test_permission_denial_prevents_confirmation():
    calls = []

    def confirm(tool):
        calls.append(tool.name)
        return True

    permissions = PermissionPolicy(
        blocklist={
            "delete_file"
        }
    )

    safety = SafetyPolicy(
        permissions=permissions,
        confirm=confirm,
    )

    tool = make_dangerous_tool()

    assert not safety.permits(tool)

    assert calls == []


# ============================================================
# CONFIRMATION CAN BE USED REPEATEDLY
# ============================================================

def test_confirmation_is_called_each_time():
    calls = []

    def confirm(tool):
        calls.append(tool.name)
        return True

    safety = SafetyPolicy(
        confirm=confirm
    )

    tool = make_dangerous_tool()

    assert safety.permits(tool)
    assert safety.permits(tool)
    assert safety.permits(tool)

    assert calls == [
        "delete_file",
        "delete_file",
        "delete_file",
    ]


# ============================================================
# INVALID CALLBACK
# ============================================================

def test_invalid_confirmation_callback_fails():
    try:
        SafetyPolicy(
            confirm="yes"
        )
        assert False
    except ValueError:
        assert True