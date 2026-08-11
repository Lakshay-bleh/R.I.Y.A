from riya.tools.pipeline import (
    PipelineBuilder,
    ToolPipeline,
)


class FakeResult:
    def __init__(
        self,
        value=None,
        success=True,
        error=None,
    ):
        self.value = value
        self.success = success
        self.error = error


class FakeExecutor:
    def __init__(self):
        self.calls = []

    def execute(self, name, **arguments):
        self.calls.append(
            (name, arguments)
        )

        if name == "first":
            return FakeResult("FIRST")

        if name == "second":
            return FakeResult(
                arguments["value"] + "-SECOND"
            )

        return FakeResult(name)


def test_pipeline_starts_empty():
    pipeline = ToolPipeline()

    assert len(pipeline) == 0


def test_pipeline_add():
    pipeline = ToolPipeline()

    result = pipeline.add(
        "echo",
        text="hello",
    )

    assert result is pipeline
    assert len(pipeline) == 1


def test_pipeline_step():
    pipeline = ToolPipeline()

    pipeline.add(
        "echo",
        text="hello",
        input_key="value",
    )

    step = pipeline.steps[0]

    assert step.tool == "echo"
    assert step.arguments == {
        "text": "hello",
    }
    assert step.input_key == "value"


def test_pipeline_executes_in_order():
    pipeline = ToolPipeline()

    pipeline.add("first")
    pipeline.add(
        "second",
        input_key="value",
    )

    executor = FakeExecutor()

    result = pipeline.execute(executor)

    assert result.success is True

    assert executor.calls == [
        ("first", {}),
        (
            "second",
            {"value": "FIRST"},
        ),
    ]


def test_pipeline_passes_previous_output():
    pipeline = ToolPipeline()

    pipeline.add("first")
    pipeline.add(
        "second",
        input_key="value",
    )

    result = pipeline.execute(
        FakeExecutor()
    )

    assert result.last().value == "FIRST-SECOND"


def test_pipeline_preserves_results():
    pipeline = ToolPipeline()

    pipeline.add("first")
    pipeline.add(
        "second",
        input_key="value",
    )

    result = pipeline.execute(
        FakeExecutor()
    )

    assert len(result.results) == 2


def test_pipeline_stops_on_failure():
    class FailingExecutor:
        def __init__(self):
            self.calls = []

        def execute(self, name, **arguments):
            self.calls.append(name)

            if name == "fail":
                return FakeResult(
                    success=False,
                    error="failed",
                )

            return FakeResult(
                value=name
            )

    pipeline = ToolPipeline()

    pipeline.add("first")
    pipeline.add("fail")
    pipeline.add("never")

    executor = FailingExecutor()

    result = pipeline.execute(executor)

    assert result.success is False
    assert result.failed_at == 1
    assert result.error == "failed"

    assert executor.calls == [
        "first",
        "fail",
    ]


def test_pipeline_clear():
    pipeline = ToolPipeline()

    pipeline.add("first")
    pipeline.add("second")

    assert pipeline.clear() is pipeline
    assert len(pipeline) == 0


def test_empty_pipeline_succeeds():
    pipeline = ToolPipeline()

    result = pipeline.execute(
        FakeExecutor()
    )

    assert result.success is True
    assert result.results == []


def test_pipeline_builder():
    pipeline = (
        PipelineBuilder()
        .then("first")
        .then(
            "second",
            input_key="value",
        )
        .build()
    )

    assert isinstance(
        pipeline,
        ToolPipeline,
    )

    assert [
        step.tool
        for step in pipeline
    ] == [
        "first",
        "second",
    ]


def test_pipeline_result_unwrap():
    pipeline = ToolPipeline()
    pipeline.add("first")

    result = pipeline.execute(
        FakeExecutor()
    )

    assert result.unwrap() == result.results


def test_pipeline_result_serialization():
    pipeline = ToolPipeline()
    pipeline.add("first")

    result = pipeline.execute(
        FakeExecutor()
    )

    data = result.serialize()

    assert data["success"] is True
    assert data["error"] is None
    assert data["failed_at"] is None