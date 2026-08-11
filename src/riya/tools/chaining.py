from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class ChainStep:
    tool: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass
class ChainResult:
    success: bool
    results: list[Any] = field(default_factory=list)
    error: str | None = None
    failed_at: int | None = None

    def unwrap(self):
        if not self.success:
            raise RuntimeError(
                self.error or "Tool chain failed."
            )

        return self.results

    def last(self):
        if not self.results:
            return None

        return self.results[-1]

    def serialize(self):
        return {
            "success": self.success,
            "results": self.results,
            "error": self.error,
            "failed_at": self.failed_at,
        }

    def __bool__(self):
        return self.success


class ToolChain:
    def __init__(self):
        self.steps: list[ChainStep] = []

    def add(
        self,
        tool: str,
        **arguments,
    ):
        if not isinstance(tool, str):
            raise TypeError(
                "Tool name must be a string."
            )

        tool = tool.strip()

        if not tool:
            raise ValueError(
                "Tool name cannot be empty."
            )

        self.steps.append(
            ChainStep(
                tool=tool,
                arguments=arguments,
            )
        )

        return self

    def clear(self):
        self.steps.clear()
        return self

    def __len__(self):
        return len(self.steps)

    def __iter__(self):
        return iter(self.steps)

    def execute(
        self,
        executor: Any,
    ) -> ChainResult:
        results = []

        for index, step in enumerate(self.steps):
            try:
                result = executor.execute(
                    step.tool,
                    **step.arguments,
                )
            except Exception as error:
                return ChainResult(
                    success=False,
                    results=results,
                    error=str(error),
                    failed_at=index,
                )

            results.append(result)

            if hasattr(result, "success"):
                if not result.success:
                    return ChainResult(
                        success=False,
                        results=results,
                        error=getattr(
                            result,
                            "error",
                            None,
                        ),
                        failed_at=index,
                    )

        return ChainResult(
            success=True,
            results=results,
        )


class ChainBuilder:
    def __init__(self):
        self._chain = ToolChain()

    def then(
        self,
        tool: str,
        **arguments,
    ):
        self._chain.add(
            tool,
            **arguments,
        )

        return self

    def build(self):
        return self._chain