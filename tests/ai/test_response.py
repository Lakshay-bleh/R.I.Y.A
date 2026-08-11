from riya.ai.response import ModelResponse


def test_response_creation():
    response = ModelResponse(
        text="Hello",
        prompt_tokens=5,
        completion_tokens=2,
        finish_reason="stop",
    )

    assert response.text == "Hello"
    assert response.prompt_tokens == 5
    assert response.completion_tokens == 2
    assert response.finish_reason == "stop"