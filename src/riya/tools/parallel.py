from concurrent.futures import ThreadPoolExecutor

from riya.tools.result import ToolResult


class ParallelToolExecutor:
    """
    Runs multiple RIYA tools concurrently.

    Results always preserve the same order as the input calls.
    """

    def __init__(self, executor):
        self.executor = executor

    def execute(
        self,
        calls,
        max_workers=None,
    ) -> list[ToolResult]:
        if calls is None:
            return []

        calls = list(calls)

        if not calls:
            return []

        if max_workers is not None:
            if isinstance(max_workers, bool):
                raise ValueError(
                    "max_workers must be a positive integer or None."
                )

            if not isinstance(max_workers, int):
                raise ValueError(
                    "max_workers must be a positive integer or None."
                )

            if max_workers <= 0:
                raise ValueError(
                    "max_workers must be a positive integer or None."
                )

        def run(call):
            try:
                if isinstance(call, str):
                    return self.executor.execute(call)

                if not isinstance(call, (tuple, list)):
                    return ToolResult.failure(
                        "Invalid parallel tool call.",
                        tool=None,
                    )

                if not call:
                    return ToolResult.failure(
                        "Invalid parallel tool call.",
                        tool=None,
                    )

                name = call[0]
                args = call[1] if len(call) > 1 else ()
                kwargs = call[2] if len(call) > 2 else {}

                if args is None:
                    args = ()

                if kwargs is None:
                    kwargs = {}

                return self.executor.execute(
                    name,
                    *args,
                    **kwargs,
                )

            except Exception as error:
                return ToolResult.failure(
                    f"{type(error).__name__}: {error}",
                    tool=(
                        call
                        if isinstance(call, str)
                        else None
                    ),
                )

        with ThreadPoolExecutor(
            max_workers=max_workers,
        ) as pool:
            futures = [
                pool.submit(run, call)
                for call in calls
            ]

            # Calling result() in submission order preserves
            # the same order as the input calls.
            return [
                future.result()
                for future in futures
            ]