"""Run one tool for a caller that cannot be asked (automations, devices, the
daemon): safe tools run, dangerous ones are held for approval."""

from __future__ import annotations

from riya.approvals import Approvals
from riya.tools.never_allowed import check_call
from riya.tools.safety import RiskLevel, risk_of


def run_tool(service, guard: Approvals, name: str, arguments: dict, source: str, autonomous: bool = False):
    blocked = check_call(name, arguments)

    if blocked:
        raise PermissionError(f"'{blocked}' is never allowed")

    tool = service.get_tool(name)

    if tool is None:
        raise KeyError(f"no tool '{name}'")

    if risk_of(tool) == RiskLevel.DANGEROUS and not autonomous:
        return {"held": guard.hold_confirm(source)(tool, arguments)}

    if autonomous:
        service.api.safety.approvals.approve(name, once=True)

    outcome = service.execute_tool(name, **arguments)

    if not outcome.success:
        raise RuntimeError(str(outcome.error))

    return outcome.value
