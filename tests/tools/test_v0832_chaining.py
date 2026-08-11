from riya.tools.chaining import (
    ChainBuilder,
    ChainResult,
    ToolChain,
)


class FakeResult:
    def __init__(
        self,
        success=True,
        value=None,
        error=None,
    ):
        self.success = success
        self.value = value
        self.error = error


class FakeExecutor:
    def __init__(self):
        self.calls = []

    def execute(
        self,
        name,
        **arguments,
    ):
        self.calls.append(
            (
                name,
                arguments,
            )
        )

        return FakeResult(
            success=True,
            value=name,
        )


def test_chain_starts_empty():
    chain = ToolChain()

    assert len(chain) == 0
    assert list(chain) == []


def test_add_step():
    chain = ToolChain()

    chain.add(
        "echo",
        text="hello",
    )

    assert len(chain) == 1

    step = chain.steps[0]

    assert step.tool == "echo"
    assert step.arguments == {
        "text": "hello",
    }


def test_add_returns_chain():
    chain = ToolChain()

    result = chain.add("echo")

    assert result is chain


def test_chain_steps_are_ordered():
    chain = ToolChain()

    chain.add("first")
    chain.add("second")
    chain.add("third")

    assert [
        step.tool
        for step in chain
    ] == [
        "first",
        "second",
        "third",
    ]


def test_chain_execution():
    chain = ToolChain()

    chain.add(
        "first",
        value=1,
    )

    chain.add(
        "second",
        value=2,
    )

    executor = FakeExecutor()

    result = chain.execute(executor)

    assert result.success is True

    assert executor.calls == [
        (
            "first",
            {"value": 1},
        ),
        (
            "second",
            {"value": 2},
        ),
    ]


def test_chain_result_contains_results():
    chain = ToolChain()

    chain.add("first")
    chain.add("second")

    executor = FakeExecutor()

    result = chain.execute(executor)

    assert len(result.results) == 2
    assert result.results[0].value == "first"
    assert result.results[1].value == "second"


def test_chain_last():
    chain = ToolChain()

    chain.add("first")
    chain.add("second")

    result = chain.execute(
        FakeExecutor()
    )

    assert result.last().value == "second"


def test_chain_stops_after_failed_tool():
    class FailingExecutor:
        def __init__(self):
            self.calls = []

        def execute(
            self,
            name,
            **arguments,
        ):
            self.calls.append(name)

            if name == "fail":
                return FakeResult(
                    success=False,
                    error="failed",
                )

            return FakeResult(
                success=True,
                value=name,
            )

    chain = ToolChain()

    chain.add("first")
    chain.add("fail")
    chain.add("never")

    executor = FailingExecutor()

    result = chain.execute(executor)

    assert result.success is False
    assert result.failed_at == 1
    assert result.error == "failed"

    assert executor.calls == [
        "first",
        "fail",
    ]


def test_chain_clear():
    chain = ToolChain()

    chain.add("first")
    chain.add("second")

    result = chain.clear()

    assert result is chain
    assert len(chain) == 0


def test_empty_chain_succeeds():
    chain = ToolChain()

    result = chain.execute(
        FakeExecutor()
    )

    assert result.success is True
    assert result.results == []


def test_chain_result_unwrap():
    chain = ToolChain()

    chain.add("echo")

    result = chain.execute(
        FakeExecutor()
    )

    assert result.unwrap() == result.results


def test_failed_chain_is_falsy():
    class FailingExecutor:
        def execute(
            self,
            name,
            **arguments,
        ):
            return FakeResult(
                success=False,
                error="failed",
            )

    chain = ToolChain()
    chain.add("fail")

    result = chain.execute(
        FailingExecutor()
    )

    assert not result


def test_chain_serialization():
    result = ChainResult(
        success=True,
        results=["a", "b"],
    )

    data = result.serialize()

    assert data == {
        "success": True,
        "results": ["a", "b"],
        "error": None,
        "failed_at": None,
    }


def test_chain_builder():
    chain = (
        ChainBuilder()
        .then(
            "first",
            value=1,
        )
        .then(
            "second",
            value=2,
        )
        .build()
    )

    assert isinstance(
        chain,
        ToolChain,
    )

    assert [
        step.tool
        for step in chain
    ] == [
        "first",
        "second",
    ]