from dataclasses import dataclass, field
from typing import Any, Callable


MiddlewareHandler = Callable[..., Any]


@dataclass
class MiddlewareContext:
    tool: str
    arguments: dict[str, Any]
    result: Any = None
    error: Exception | None = None
    state: dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolMiddleware:
    """
    Middleware definition for tool execution.

    before:
        Runs before the next middleware/handler.

    after:
        Runs after the next middleware/handler.

    error:
        Runs when execution raises an exception.
    """

    before: MiddlewareHandler | None = None
    after: MiddlewareHandler | None = None
    error: MiddlewareHandler | None = None

    def __post_init__(self):
        if (
            self.before is not None
            and not callable(self.before)
        ):
            raise TypeError(
                "Middleware before must be callable."
            )

        if (
            self.after is not None
            and not callable(self.after)
        ):
            raise TypeError(
                "Middleware after must be callable."
            )

        if (
            self.error is not None
            and not callable(self.error)
        ):
            raise TypeError(
                "Middleware error must be callable."
            )


class MiddlewareManager:
    """
    Stores and executes middleware.

    Middleware can be registered globally or
    for an individual tool.
    """

    def __init__(self):
        self._global: list[ToolMiddleware] = []
        self._tools: dict[
            str,
            list[ToolMiddleware],
        ] = {}

    @staticmethod
    def _validate_tool(tool: str):
        if not isinstance(tool, str):
            raise TypeError(
                "Tool name must be a string."
            )

        if not tool.strip():
            raise ValueError(
                "Tool name cannot be empty."
            )

    @staticmethod
    def _validate_middleware(
        middleware: ToolMiddleware,
    ):
        if not isinstance(
            middleware,
            ToolMiddleware,
        ):
            raise TypeError(
                "middleware must be a ToolMiddleware instance."
            )

    def add(
        self,
        middleware: ToolMiddleware,
    ):
        self._validate_middleware(middleware)

        self._global.append(middleware)

        return self

    def add_for(
        self,
        tool: str,
        middleware: ToolMiddleware,
    ):
        self._validate_tool(tool)
        self._validate_middleware(middleware)

        self._tools.setdefault(
            tool,
            [],
        ).append(middleware)

        return self

    def get(
        self,
        tool: str,
    ) -> list[ToolMiddleware]:
        self._validate_tool(tool)

        return [
            *self._global,
            *self._tools.get(tool, []),
        ]

    def remove(
        self,
        middleware: ToolMiddleware,
    ):
        self._validate_middleware(middleware)

        self._global = [
            item
            for item in self._global
            if item is not middleware
        ]

        for tool in self._tools:
            self._tools[tool] = [
                item
                for item in self._tools[tool]
                if item is not middleware
            ]

        return self

    def remove_for(
        self,
        tool: str,
        middleware: ToolMiddleware,
    ):
        self._validate_tool(tool)
        self._validate_middleware(middleware)

        if tool in self._tools:
            self._tools[tool] = [
                item
                for item in self._tools[tool]
                if item is not middleware
            ]

        return self

    def clear(self):
        self._global.clear()
        self._tools.clear()

        return self

    def clear_for(self, tool: str):
        self._validate_tool(tool)

        self._tools.pop(
            tool,
            None,
        )

        return self

    def count(self) -> int:
        total = len(self._global)

        for middleware in self._tools.values():
            total += len(middleware)

        return total

    def execute(
        self,
        tool: str,
        arguments: dict[str, Any],
        handler: Callable[..., Any],
    ) -> MiddlewareContext:
        self._validate_tool(tool)

        if not isinstance(arguments, dict):
            raise TypeError(
                "arguments must be a dictionary."
            )

        if not callable(handler):
            raise TypeError(
                "handler must be callable."
            )

        context = MiddlewareContext(
            tool=tool,
            arguments=arguments,
        )

        middleware = self.get(tool)

        index = 0

        def call_next():
            nonlocal index

            if index >= len(middleware):
                context.result = handler(
                    **context.arguments
                )
                return context.result

            current = middleware[index]
            index += 1

            if current.before is not None:
                current.before(context)

            try:
                result = call_next()

                context.result = result

                if current.after is not None:
                    current.after(context)

                return result

            except Exception as error:
                context.error = error

                if current.error is not None:
                    current.error(context)

                raise

        try:
            call_next()

        except Exception:
            raise

        return context