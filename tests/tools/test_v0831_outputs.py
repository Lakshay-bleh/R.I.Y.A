from riya.tools.outputs import ToolOutput


def test_success_output():
    result = ToolOutput.success_result("hello")

    assert result.success is True
    assert result.value == "hello"
    assert result.error is None


def test_failure_output():
    result = ToolOutput.failure("Something failed.")

    assert result.success is False
    assert result.value is None
    assert result.error == "Something failed."


def test_success_is_truthy():
    result = ToolOutput.success_result("hello")

    assert result


def test_failure_is_falsy():
    result = ToolOutput.failure("failed")

    assert not result


def test_unwrap_success():
    result = ToolOutput.success_result(42)

    assert result.unwrap() == 42


def test_unwrap_failure():
    result = ToolOutput.failure("failed")

    try:
        result.unwrap()
        assert False
    except RuntimeError as error:
        assert str(error) == "failed"


def test_unwrap_or_success():
    result = ToolOutput.success_result(42)

    assert result.unwrap_or(0) == 42


def test_unwrap_or_failure():
    result = ToolOutput.failure("failed")

    assert result.unwrap_or(0) == 0


def test_output_metadata():
    result = ToolOutput.success_result(
        "hello",
        metadata={"source": "test"},
    )

    assert result.metadata["source"] == "test"


def test_output_serialization():
    result = ToolOutput.success_result(
        "hello",
        metadata={"source": "test"},
    )

    data = result.serialize()

    assert data == {
        "success": True,
        "value": "hello",
        "error": None,
        "metadata": {
            "source": "test",
        },
    }


def test_failed_output_clears_error_on_success():
    result = ToolOutput(
        value="hello",
        success=True,
        error="old error",
    )

    assert result.error is None


def test_failed_output_without_error_gets_default():
    result = ToolOutput(
        success=False,
    )

    assert result.error == "Tool execution failed."