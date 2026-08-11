from riya.ai.response import ModelResponse


def test_model_response():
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


def test_model_response_text_only():
    response = ModelResponse(text="Hello")

    assert response.text == "Hello"
    assert response.prompt_tokens is None
    assert response.completion_tokens is None
    assert response.finish_reason is None