import time

from riya.tools.registry import ToolRegistry
from riya.tools.result import ToolResult


class ToolExecutor:
    """Runs tools and turns whatever happens into a ToolResult.

    Nothing a tool does should reach the caller as an exception: a
    handler that raises produces a failed result, not a crashed RIYA.
    """

    def __init__(
        self,
        registry: ToolRegistry,
    ):
        self.registry = registry

    def execute(
        self,
        name: str,
        *args,
        **kwargs,
    ) -> ToolResult:

        started = time.monotonic()

        tool = self.registry.get(name)

        if tool is None:
            return ToolResult.failure(
                f"Tool '{name}' not found.",
                tool=name,
                duration=time.monotonic() - started,
            )

        if not tool.enabled:
            return ToolResult.failure(
                f"Tool '{name}' is disabled.",
                tool=name,
                duration=time.monotonic() - started,
            )

        try:
            value = tool.execute(*args, **kwargs)

        except Exception as error:
            # Anything at all: a bad signature, a handler bug, a
            # deliberate raise. The caller gets a result either way.
            return ToolResult.failure(
                f"{type(error).__name__}: {error}",
                tool=name,
                duration=time.monotonic() - started,
            )

        duration = time.monotonic() - started

        # A handler that already speaks ToolResult is passed through
        # rather than wrapped in a second one.
        if isinstance(value, ToolResult):
            if value.tool is None:
                value.tool = name

            if value.duration is None:
                value.duration = duration

            return value

        return ToolResult.ok(
            value,
            tool=name,
            duration=duration,
        )

    def execute_all(self, calls) -> list:
        """Run several (name, args, kwargs) calls and return results.

        Every call runs; one failure does not stop the rest.
        """

        results = []

        for call in calls:
            if isinstance(call, str):
                results.append(self.execute(call))

                continue

            name = call[0]
            args = call[1] if len(call) > 1 else ()
            kwargs = call[2] if len(call) > 2 else {}

            results.append(
                self.execute(name, *args, **kwargs)
            )

        return results
