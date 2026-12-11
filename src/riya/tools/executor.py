import threading
import time

from riya.tools.registry import ToolRegistry
from riya.tools.result import ToolResult
from riya.tools.middleware import MiddlewareManager


class ToolExecutor:
    """Runs tools and turns whatever happens into a ToolResult.

    Nothing a tool does should reach the caller as an exception:
    a handler that raises produces a failed result, not a crashed RIYA.
    """

    def __init__(
        self,
        registry: ToolRegistry,
        safety=None,
        timeout=None,
        max_calls=None,
        middleware=None,
    ):
        self.registry = registry
        self.safety = safety
        self.timeout = self._validate_timeout(timeout)
        self.max_calls = self._validate_max_calls(max_calls)

        if middleware is None:
            middleware = MiddlewareManager()

        if not isinstance(
            middleware,
            MiddlewareManager,
        ):
            raise TypeError(
                "middleware must be a MiddlewareManager."
            )

        self.middleware = middleware

        self.calls = 0

    @staticmethod
    def _validate_timeout(timeout):
        if timeout is None:
            return None

        if isinstance(timeout, bool) or not isinstance(
            timeout,
            (int, float),
        ):
            raise ValueError(
                "timeout must be a number of seconds or None."
            )

        if timeout <= 0:
            raise ValueError(
                "timeout must be greater than zero."
            )

        return float(timeout)

    @staticmethod
    def _validate_max_calls(max_calls):
        if max_calls is None:
            return None

        if isinstance(max_calls, bool) or not isinstance(
            max_calls,
            int,
        ):
            raise ValueError(
                "max_calls must be an integer or None."
            )

        if max_calls < 0:
            raise ValueError(
                "max_calls cannot be negative."
            )

        return max_calls

    def reset_calls(self) -> int:
        """Zero the execution counter. Returns what it was."""

        previous = self.calls
        self.calls = 0

        return previous

    def _run_with_timeout(
        self,
        tool,
        args,
        kwargs,
    ):
        """Run a handler with a caller-side timeout."""

        outcome = {}

        def worker():
            try:
                outcome["value"] = tool.execute(
                    *args,
                    **kwargs,
                )

            except Exception as error:
                outcome["error"] = error

        thread = threading.Thread(
            target=worker,
            daemon=True,
        )

        thread.start()
        thread.join(self.timeout)

        if thread.is_alive():
            raise TimeoutError(
                f"Tool '{tool.name}' timed out after "
                f"{self.timeout} seconds."
            )

        if "error" in outcome:
            raise outcome["error"]

        return outcome.get("value")

    def _execute_tool(
        self,
        tool,
        args,
        kwargs,
    ):
        """Execute the actual tool handler."""

        if self.timeout is None:
            return tool.execute(
                *args,
                **kwargs,
            )

        return self._run_with_timeout(
            tool,
            args,
            kwargs,
        )

    def execute(
        self,
        name: str,
        /,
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

        if (
            self.max_calls is not None
            and self.calls >= self.max_calls
        ):
            return ToolResult.failure(
                f"Execution limit of "
                f"{self.max_calls} calls reached.",
                tool=name,
                duration=time.monotonic() - started,
            )

        # Safety runs before the execution counter moves.
        if self.safety is not None:
            denial = self.safety.check(tool)

            if denial is not None:
                return ToolResult.failure(
                    denial,
                    tool=name,
                    duration=time.monotonic() - started,
                )

        self.calls += 1

        # Middleware receives keyword arguments because the
        # middleware context is dictionary-based.
        middleware_arguments = dict(kwargs)

        # Positional arguments are preserved separately.
        if args:
            middleware_arguments["_args"] = args

        try:
            # -------------------------
            # Middleware + execution
            # -------------------------

            def handler(**arguments):
                positional = arguments.pop(
                    "_args",
                    (),
                )

                return self._execute_tool(
                    tool,
                    positional,
                    arguments,
                )

            context = self.middleware.execute(
                name,
                middleware_arguments,
                handler,
            )

            value = context.result

        except Exception as error:
            # Middleware errors and tool errors both become
            # ToolResult failures.
            return ToolResult.failure(
                f"{type(error).__name__}: {error}",
                tool=name,
                duration=time.monotonic() - started,
            )

        duration = time.monotonic() - started

        # A handler that already speaks ToolResult is passed
        # through rather than wrapped in another result.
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
        """Run several (name, args, kwargs) calls.

        Every call runs; one failure does not stop the rest.
        """

        results = []

        for call in calls:
            if isinstance(call, str):
                results.append(
                    self.execute(call)
                )

                continue

            name = call[0]
            args = (
                call[1]
                if len(call) > 1
                else ()
            )
            kwargs = (
                call[2]
                if len(call) > 2
                else {}
            )

            results.append(
                self.execute(
                    name,
                    *args,
                    **kwargs,
                )
            )

        return results

    def execute_parallel(
        self,
        calls,
        max_workers=None,
    ) -> list:
        """
        Execute multiple tools concurrently.

        Results preserve the input order.
        """

        from riya.tools.parallel import ParallelToolExecutor

        parallel = ParallelToolExecutor(self)

        return parallel.execute(
            calls,
            max_workers=max_workers,
        )