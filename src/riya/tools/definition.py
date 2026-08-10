from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class Tool:
    """
    Represents a capability that RIYA can execute.
    """

    name: str
    description: str
    handler: Callable[..., Any]

    metadata: dict[str, Any] = field(
        default_factory=dict
    )

    enabled: bool = True

    def execute(self, *args, **kwargs):
        """
        Execute the tool's handler.
        """

        return self.handler(
            *args,
            **kwargs,
        )