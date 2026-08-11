import time

import pytest

from riya.tools import Tool, ToolAPI, ToolMetadata, ToolRegistry
from riya.tools.executor import ToolExecutor
from riya.tools.safety import (
    ApprovalStore,
    PermissionPolicy,
    RiskLevel,
    SafetyPolicy,
    is_dangerous,
    risk_of,
)


def make_tool(
    name="read_file",
    description=None,
    capabilities=("read",),
    risk="",
    handler=None,
):
    return Tool(
        name=name,
        description=description or f"The {name} tool.",
        handler=handler or (lambda *a, **k: "ok"),
        metadata=ToolMetadata(
            capabilities=list(capabilities),
            risk=risk,
        ),
    )


# ============================================================
# v0.8.14 DANGEROUS-TOOL DETECTION
# ============================================================


def test_read_only_tool_is_safe():
    assert risk_of(make_tool(capabilities=["read"])) == RiskLevel.SAFE


def test_write_capability_is_dangerous():
    assert is_dangerous(make_tool(capabilities=["write"]))


def test_shell_capability_is_dangerous():
    assert is_dangerous(make_tool(capabilities=["shell"]))


def test_destructive_wording_is_dangerous():
    tool = make_tool(
        name="cleanup",
        description="Wipe the cache directory.",
        capabilities=[],
    )

    assert is_dangerous(tool)


def test_destructive_name_is_dangerous():
    assert is_dangerous(
        make_tool(name="rm", description="Get rid of a path.", capabilities=[])
    )


def test_silence_is_not_treated_as_safe():
    # No capabilities, innocuous wording: we still do not assume safe.
    tool = make_tool(name="thing", description="Does a thing.", capabilities=[])

    assert risk_of(tool) == RiskLevel.MODERATE


def test_declared_risk_wins():
    tool = make_tool(capabilities=["delete"], risk="safe")

    assert risk_of(tool) == RiskLevel.SAFE


def test_declared_risk_can_raise_the_level():
    tool = make_tool(capabilities=["read"], risk="dangerous")

    assert is_dangerous(tool)


def test_invalid_declared_risk_is_rejected():
    with pytest.raises(ValueError):
        ToolMetadata(risk="apocalyptic")


# ============================================================
# v0.8.12 PERMISSION SYSTEM
# ============================================================


def test_blocklist_denies():
    policy = PermissionPolicy(blocklist=["read_file"])

    assert not policy.permits(make_tool())
    assert "denied by policy" in policy.reason(make_tool())


def test_allow_by_default_permits_unknown_tools():
    assert PermissionPolicy().permits(make_tool())


def test_allowlist_mode_denies_unknown_tools():
    policy = PermissionPolicy(allow_by_default=False)

    assert not policy.permits(make_tool())
    assert "not on the allowlist" in policy.reason(make_tool())


def test_allowlist_mode_permits_listed_tools():
    policy = PermissionPolicy(
        allowlist=["read_file"],
        allow_by_default=False,
    )

    assert policy.permits(make_tool())


def test_deny_beats_allow():
    policy = PermissionPolicy()

    policy.allow("read_file")
    policy.deny("read_file")

    assert not policy.permits(make_tool())


def test_allow_clears_a_denial():
    policy = PermissionPolicy(blocklist=["read_file"])

    policy.allow("read_file")

    assert policy.permits(make_tool())


def test_max_risk_blocks_dangerous_tools():
    policy = PermissionPolicy(max_risk=RiskLevel.LOW)

    dangerous = make_tool(name="delete_file", capabilities=["delete"])

    assert not policy.permits(dangerous)
    assert "exceeds" in policy.reason(dangerous)


def test_max_risk_allows_within_the_limit():
    policy = PermissionPolicy(max_risk=RiskLevel.SAFE)

    assert policy.permits(make_tool(capabilities=["read"]))


# ============================================================
# v0.8.13 TOOL APPROVAL
# ============================================================


def test_standing_approval_persists():
    approvals = ApprovalStore()

    approvals.approve("delete_file")

    assert approvals.consume("delete_file")
    assert approvals.consume("delete_file")


def test_one_shot_approval_is_used_up():
    approvals = ApprovalStore()

    approvals.approve("delete_file", once=True)

    assert approvals.consume("delete_file")
    assert not approvals.consume("delete_file")


def test_one_shot_approvals_stack():
    approvals = ApprovalStore()

    approvals.approve("delete_file", once=True)
    approvals.approve("delete_file", once=True)

    assert approvals.consume("delete_file")
    assert approvals.consume("delete_file")
    assert not approvals.consume("delete_file")


def test_revoke():
    approvals = ApprovalStore()

    approvals.approve("delete_file")

    assert approvals.revoke("delete_file")
    assert not approvals.is_approved("delete_file")
    assert not approvals.revoke("delete_file")


def test_clear_approvals():
    approvals = ApprovalStore()

    approvals.approve("a")
    approvals.approve("b", once=True)

    assert approvals.clear() == 2


def test_unapproved_dangerous_tool_is_refused():
    policy = SafetyPolicy()

    dangerous = make_tool(name="delete_file", capabilities=["delete"])

    assert not policy.permits(dangerous)
    assert "not been approved" in policy.check(dangerous)


def test_approved_dangerous_tool_runs():
    policy = SafetyPolicy()

    policy.approvals.approve("delete_file")

    assert policy.permits(
        make_tool(name="delete_file", capabilities=["delete"])
    )


def test_safe_tools_need_no_approval():
    assert SafetyPolicy().permits(make_tool(capabilities=["read"]))


def test_require_approval_can_be_turned_off():
    policy = SafetyPolicy(require_approval=False)

    assert policy.permits(
        make_tool(name="delete_file", capabilities=["delete"])
    )


def test_denied_call_does_not_burn_a_one_shot_approval():
    policy = SafetyPolicy(
        permissions=PermissionPolicy(blocklist=["delete_file"])
    )

    policy.approvals.approve("delete_file", once=True)

    dangerous = make_tool(name="delete_file", capabilities=["delete"])

    assert not policy.permits(dangerous)

    # The permission denial came first, so the approval is intact.
    assert policy.approvals.is_approved("delete_file")


# ============================================================
# v0.8.15 CONFIRMATION MECHANISM
# ============================================================


def test_confirm_allows_execution():
    policy = SafetyPolicy(confirm=lambda tool: True)

    assert policy.permits(
        make_tool(name="delete_file", capabilities=["delete"])
    )


def test_confirm_can_decline():
    policy = SafetyPolicy(confirm=lambda tool: False)

    dangerous = make_tool(name="delete_file", capabilities=["delete"])

    assert not policy.permits(dangerous)
    assert "was declined" in policy.check(dangerous)


def test_confirm_receives_the_tool():
    seen = []

    policy = SafetyPolicy(confirm=lambda tool: seen.append(tool.name) or True)

    policy.permits(make_tool(name="delete_file", capabilities=["delete"]))

    assert seen == ["delete_file"]


def test_confirm_is_not_asked_for_safe_tools():
    seen = []

    policy = SafetyPolicy(confirm=lambda tool: seen.append(tool) or True)

    policy.permits(make_tool(capabilities=["read"]))

    assert seen == []


def test_a_raising_confirm_denies():
    def confirm(tool):
        raise RuntimeError("no tty")

    policy = SafetyPolicy(confirm=confirm)

    denial = policy.check(
        make_tool(name="delete_file", capabilities=["delete"])
    )

    assert "Confirmation" in denial
    assert "no tty" in denial


def test_confirm_must_be_callable():
    with pytest.raises(ValueError):
        SafetyPolicy(confirm="yes")


# ============================================================
# SAFETY THROUGH THE EXECUTOR
# ============================================================


def test_executor_refuses_denied_tools():
    api = ToolAPI(
        safety=SafetyPolicy(
            permissions=PermissionPolicy(blocklist=["delete_file"])
        )
    )

    api.register(make_tool(name="delete_file", capabilities=["delete"]))

    result = api.execute("delete_file")

    assert not result.success
    assert "denied by policy" in result.error


def test_executor_runs_approved_tools():
    safety = SafetyPolicy()
    safety.approvals.approve("delete_file")

    api = ToolAPI(safety=safety)

    api.register(
        make_tool(
            name="delete_file",
            capabilities=["delete"],
            handler=lambda: "deleted",
        )
    )

    result = api.execute("delete_file")

    assert result.success
    assert result.value == "deleted"


# ============================================================
# v0.8.16 EXECUTION LIMITS
# ============================================================


def test_max_calls_stops_further_execution():
    api = ToolAPI(max_calls=2)

    api.create("add", "Add.", lambda a, b: a + b)

    assert api.execute("add", 1, 1).success
    assert api.execute("add", 1, 1).success

    third = api.execute("add", 1, 1)

    assert not third.success
    assert "Execution limit" in third.error


def test_reset_calls():
    api = ToolAPI(max_calls=1)

    api.create("add", "Add.", lambda a, b: a + b)

    api.execute("add", 1, 1)

    assert not api.execute("add", 1, 1).success

    api.executor.reset_calls()

    assert api.execute("add", 1, 1).success


def test_refused_calls_do_not_count():
    safety = SafetyPolicy(
        permissions=PermissionPolicy(blocklist=["delete_file"])
    )

    api = ToolAPI(safety=safety, max_calls=1)

    api.register(make_tool(name="delete_file", capabilities=["delete"]))
    api.create("add", "Add.", lambda a, b: a + b)

    api.execute("delete_file")

    # The refusal must not have eaten the single allowed call.
    assert api.execute("add", 1, 1).success


def test_invalid_limits_are_rejected():
    with pytest.raises(ValueError):
        ToolExecutor(ToolRegistry(), max_calls=-1)

    with pytest.raises(ValueError):
        ToolExecutor(ToolRegistry(), timeout=0)

    with pytest.raises(ValueError):
        ToolExecutor(ToolRegistry(), timeout="soon")


# ============================================================
# v0.8.17 ERROR ISOLATION
# ============================================================


def test_a_raising_tool_does_not_escape():
    api = ToolAPI()

    api.create("explode", "Fails.", lambda: 1 / 0)

    result = api.execute("explode")

    assert not result.success
    assert "ZeroDivisionError" in result.error


def test_one_failure_does_not_stop_the_batch():
    api = ToolAPI()

    api.create("add", "Add.", lambda a, b: a + b)
    api.create("explode", "Fails.", lambda: 1 / 0)

    results = api.execute_all([("add", (1, 1)), "explode", ("add", (2, 2))])

    assert [r.success for r in results] == [True, False, True]


def test_a_tool_raising_base_exception_subclass():
    api = ToolAPI()

    def rude():
        raise KeyboardInterrupt("stop")

    api.create("rude", "Interrupts.", rude)

    # KeyboardInterrupt is not an Exception, so it is deliberately not
    # swallowed: the user pressing Ctrl-C must still work.
    with pytest.raises(KeyboardInterrupt):
        api.execute("rude")


# ============================================================
# v0.8.18 TOOL TIMEOUT
# ============================================================


def test_slow_tool_times_out():
    api = ToolAPI(timeout=0.05)

    api.create("slow", "Takes too long.", lambda: time.sleep(2))

    result = api.execute("slow")

    assert not result.success
    assert "timed out" in result.error


def test_fast_tool_is_unaffected():
    api = ToolAPI(timeout=2)

    api.create("fast", "Quick.", lambda: "done")

    result = api.execute("fast")

    assert result.success
    assert result.value == "done"


def test_timeout_still_reports_handler_errors():
    api = ToolAPI(timeout=2)

    api.create("explode", "Fails.", lambda: 1 / 0)

    result = api.execute("explode")

    assert not result.success
    assert "ZeroDivisionError" in result.error
