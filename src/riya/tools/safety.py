"""
RIYA tool safety and permission system.

v0.8.12
Permission System
"""

from enum import Enum


class RiskLevel(str, Enum):
    """Risk levels used by the tool permission system."""

    SAFE = "safe"
    LOW = "low"
    MODERATE = "moderate"
    DANGEROUS = "dangerous"


RISK_ORDER = {
    RiskLevel.SAFE: 0,
    RiskLevel.LOW: 1,
    RiskLevel.MODERATE: 2,
    RiskLevel.DANGEROUS: 3,
}


class ToolPermissionError(RuntimeError):
    """Raised when a tool is not permitted to execute."""


class ApprovalRequired(RuntimeError):
    """Raised when a tool requires approval before execution."""


class PermissionPolicy:
    """
    Controls which tools are permitted to execute.

    Two modes are supported:

    allow_by_default=True
        Tools are allowed unless explicitly denied.

    allow_by_default=False
        Only explicitly allowed tools may execute.

    Denials always take priority over allowances.
    """

    def __init__(
        self,
        allowlist=None,
        blocklist=None,
        allow_by_default: bool = True,
        max_risk=RiskLevel.DANGEROUS,
    ):
        self.allowlist = set(
            allowlist or ()
        )

        self.blocklist = set(
            blocklist or ()
        )

        self.allow_by_default = bool(
            allow_by_default
        )

        self.max_risk = RiskLevel(
            max_risk
        )

    # ========================================================
    # ALLOW / DENY
    # ========================================================

    def allow(self, name: str):
        """
        Explicitly allow a tool.

        Allowing a tool also removes it from
        the blocklist.
        """

        self._validate_name(name)

        self.allowlist.add(name)
        self.blocklist.discard(name)

        return self

    def deny(self, name: str):
        """
        Explicitly deny a tool.

        Denying a tool also removes it from
        the allowlist.
        """

        self._validate_name(name)

        self.blocklist.add(name)
        self.allowlist.discard(name)

        return self

    def remove_allow(self, name: str) -> bool:
        """Remove a tool from the allowlist."""

        if name not in self.allowlist:
            return False

        self.allowlist.remove(name)

        return True

    def remove_deny(self, name: str) -> bool:
        """Remove a tool from the blocklist."""

        if name not in self.blocklist:
            return False

        self.blocklist.remove(name)

        return True

    # ========================================================
    # DECISION
    # ========================================================

    def reason(self, tool) -> str | None:
        """
        Return the reason a tool is denied.

        Returns None when the tool is permitted.
        """

        name = tool.name

        # Explicit denial always wins.
        if name in self.blocklist:
            return (
                f"Tool '{name}' is denied by policy."
            )

        # Allowlist mode requires explicit permission.
        if (
            not self.allow_by_default
            and name not in self.allowlist
        ):
            return (
                f"Tool '{name}' is not on the allowlist."
            )

        # Check risk ceiling.
        risk = risk_of(tool)

        if (
            RISK_ORDER[risk]
            > RISK_ORDER[self.max_risk]
        ):
            return (
                f"Tool '{name}' is {risk.value}, "
                f"which exceeds the maximum allowed "
                f"risk of {self.max_risk.value}."
            )

        return None

    def permits(self, tool) -> bool:
        """Return True when the tool is permitted."""

        return self.reason(tool) is None

    # ========================================================
    # HELPERS
    # ========================================================

    @staticmethod
    def _validate_name(name: str):
        if not isinstance(name, str):
            raise TypeError(
                "Tool name must be a string."
            )

        if not name.strip():
            raise ValueError(
                "Tool name cannot be empty."
            )

    def __contains__(self, name) -> bool:
        return (
            name in self.allowlist
            or name in self.blocklist
        )

    def __repr__(self) -> str:
        return (
            "PermissionPolicy("
            f"allowlist={sorted(self.allowlist)!r}, "
            f"blocklist={sorted(self.blocklist)!r}, "
            f"allow_by_default="
            f"{self.allow_by_default!r}, "
            f"max_risk="
            f"{self.max_risk.value!r})"
        )


# ============================================================
# RISK HELPERS
# ============================================================

DANGEROUS_CAPABILITIES = frozenset(
    {
        "delete",
        "execute",
        "install",
        "kill",
        "network",
        "shell",
        "sudo",
        "write",
    }
)


DANGEROUS_KEYWORDS = frozenset(
    {
        "delete",
        "destroy",
        "drop",
        "erase",
        "format",
        "kill",
        "overwrite",
        "purge",
        "remove",
        "rm",
        "shutdown",
        "sudo",
        "terminate",
        "truncate",
        "uninstall",
        "wipe",
    }
)


def risk_of(tool) -> RiskLevel:
    """
    Determine the risk level of a tool.

    Explicit metadata wins.

    Otherwise dangerous capabilities are checked.

    Finally the name and description are inspected.

    If the tool provides no useful safety information,
    it is treated as MODERATE rather than SAFE.
    """

    declared = tool.metadata.get(
        "risk"
    )

    if declared:
        return RiskLevel(
            declared
        )

    capabilities = {
        capability.lower()
        for capability in (
            tool.metadata.capabilities
        )
    }

    if (
        capabilities
        & DANGEROUS_CAPABILITIES
    ):
        return RiskLevel.DANGEROUS

    text = (
        f"{tool.name} "
        f"{tool.description}"
    ).lower()

    words = {
        word.strip(
            ".,:;!?()[]"
        )
        for word in text.split()
    }

    if words & DANGEROUS_KEYWORDS:
        return RiskLevel.DANGEROUS

    if capabilities and (
        capabilities
        <= {
            "read",
            "list",
            "inspect",
        }
    ):
        return RiskLevel.SAFE

    return RiskLevel.MODERATE


def is_dangerous(tool) -> bool:
    """Return True when the tool is dangerous."""

    return (
        risk_of(tool)
        == RiskLevel.DANGEROUS
    )


# ============================================================
# APPROVAL STORE
# ============================================================

class ApprovalStore:
    """
    Stores standing and one-shot approvals.

    This belongs to the later v0.8.13 approval milestone,
    but remains here for compatibility with the existing
    safety layer.
    """

    def __init__(self):
        self._standing = set()
        self._once = {}

    def approve(
        self,
        name: str,
        once: bool = False,
    ):
        if once:
            self._once[name] = (
                self._once.get(name, 0)
                + 1
            )

            return self

        self._standing.add(name)

        return self

    def revoke(
        self,
        name: str,
    ) -> bool:

        had = (
            name in self._standing
            or name in self._once
        )

        self._standing.discard(name)
        self._once.pop(name, None)

        return had

    def is_approved(
        self,
        name: str,
    ) -> bool:

        return (
            name in self._standing
            or self._once.get(
                name,
                0,
            ) > 0
        )

    def consume(
        self,
        name: str,
    ) -> bool:

        if name in self._standing:
            return True

        remaining = self._once.get(
            name,
            0,
        )

        if remaining <= 0:
            return False

        if remaining == 1:
            del self._once[name]
        else:
            self._once[name] = (
                remaining - 1
            )

        return True

    def clear(self) -> int:

        count = (
            len(self._standing)
            + len(self._once)
        )

        self._standing = set()
        self._once = {}

        return count


# ============================================================
# SAFETY POLICY
# ============================================================

class SafetyPolicy:
    """
    Complete safety gate.

    PermissionPolicy decides whether the tool is allowed.

    ApprovalStore handles explicit approval.

    Confirmation can be used when an interactive
    confirmation callback is supplied.
    """

    def __init__(
        self,
        permissions=None,
        approvals=None,
        require_approval: bool = True,
        confirm=None,
    ):
        self.permissions = (
            permissions
            if permissions is not None
            else PermissionPolicy()
        )

        self.approvals = (
            approvals
            if approvals is not None
            else ApprovalStore()
        )

        self.require_approval = bool(
            require_approval
        )

        if (
            confirm is not None
            and not callable(confirm)
        ):
            raise ValueError(
                "confirm must be callable."
            )

        self.confirm = confirm

    def check(
        self,
        tool,
    ) -> str | None:

        denial = self.permissions.reason(
            tool
        )

        if denial is not None:
            return denial

        if (
            not self.require_approval
            or not is_dangerous(tool)
        ):
            return None

        if self.approvals.consume(
            tool.name
        ):
            return None

        if self.confirm is not None:
            try:
                agreed = self.confirm(
                    tool
                )

            except Exception as error:
                return (
                    f"Confirmation for "
                    f"'{tool.name}' failed: "
                    f"{error}"
                )

            if agreed:
                return None

            return (
                f"Execution of "
                f"'{tool.name}' was declined."
            )

        return (
            f"Tool '{tool.name}' is dangerous "
            f"and has not been approved."
        )

    def permits(
        self,
        tool,
    ) -> bool:

        return self.check(tool) is None