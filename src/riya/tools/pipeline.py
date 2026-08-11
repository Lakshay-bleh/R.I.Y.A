from dataclasses import dataclass, field
from typing import Any


@dataclass
class PipelineStep:
    tool: str
    arguments: dict[str, Any] = field(default_factory=dict)
    input_key: str | None = None


@dataclass
class PipelineResult:
    success: bool
    results: list[Any] = field(default_factory=list)
    error: str | None = None
    failed_at: int | None = None

    def last(self):
        if not self.results:
            return None

        return self.results[-1]

    def unwrap(self):
        if not self.success:
            raise RuntimeError(
                self.error or "Tool pipeline failed."
            )

        return self.results

    def serialize(self):
        return {
            "success": self.success,
            "results": self.results,
            "error": self.error,
            "failed_at": self.failed_at,
        }

    def __bool__(self):
        return self.success


class ToolPipeline:
    def __init__(self):
        self.steps: list[PipelineStep] = []

    def add(
        self,
        tool: str,
        arguments: dict[str, Any] | None = None,
        input_key: str | None = None,
        **kwargs,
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

        if arguments is not None:
            if not isinstance(arguments, dict):
                raise TypeError(
                    "Pipeline arguments must be a dictionary."
                )

            merged = dict(arguments)
            merged.update(kwargs)
        else:
            merged = kwargs

        if input_key is not None:
            if not isinstance(input_key, str):
                raise TypeError(
                    "Pipeline input key must be a string."
                )

            input_key = input_key.strip()

            if not input_key:
                raise ValueError(
                    "Pipeline input key cannot be empty."
                )

        self.steps.append(
            PipelineStep(
                tool=tool,
                arguments=merged,
                input_key=input_key,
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

    def execute(self, executor):
        results = []
        previous = None

        for index, step in enumerate(self.steps):
            arguments = dict(step.arguments)

            if step.input_key is not None:
                arguments[step.input_key] = previous

            try:
                result = executor.execute(
                    step.tool,
                    **arguments,
                )
            except Exception as error:
                return PipelineResult(
                    success=False,
                    results=results,
                    error=str(error),
                    failed_at=index,
                )

            results.append(result)

            if hasattr(result, "success"):
                if not result.success:
                    return PipelineResult(
                        success=False,
                        results=results,
                        error=getattr(
                            result,
                            "error",
                            None,
                        ),
                        failed_at=index,
                    )

                previous = getattr(
                    result,
                    "value",
                    result,
                )
            else:
                previous = result

        return PipelineResult(
            success=True,
            results=results,
        )


class PipelineBuilder:
    def __init__(self):
        self._pipeline = ToolPipeline()

    def then(
        self,
        tool: str,
        input_key: str | None = None,
        **arguments,
    ):
        self._pipeline.add(
            tool,
            input_key=input_key,
            **arguments,
        )

        return self

    def build(self):
        return self._pipeline