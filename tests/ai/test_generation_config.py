import pytest

from riya.ai.generation import GenerationConfig


def test_defaults():
    config = GenerationConfig()

    assert config.temperature == 0.7
    assert config.max_tokens == 512
    assert config.top_p == 0.9
    assert config.stop == ()
    assert config.repeat_penalty == 1.1


def test_negative_temperature_rejected():
    with pytest.raises(ValueError):
        GenerationConfig(temperature=-1)


def test_zero_max_tokens_rejected():
    with pytest.raises(ValueError):
        GenerationConfig(max_tokens=0)


def test_top_p_out_of_range_rejected():
    with pytest.raises(ValueError):
        GenerationConfig(top_p=0)

    with pytest.raises(ValueError):
        GenerationConfig(top_p=1.5)


def test_zero_repeat_penalty_rejected():
    with pytest.raises(ValueError):
        GenerationConfig(repeat_penalty=0)


def test_negative_repeat_penalty_rejected():
    with pytest.raises(ValueError):
        GenerationConfig(repeat_penalty=-1)


def test_stop_accepts_a_list_and_normalizes_to_a_tuple():
    config = GenerationConfig(stop=["\nUser:", "\nSystem:"])

    assert config.stop == ("\nUser:", "\nSystem:")


def test_stop_rejects_a_bare_string():
    # A bare string is iterable character-by-character, which would
    # silently turn "STOP" into five single-character stop sequences.
    with pytest.raises(TypeError):
        GenerationConfig(stop="STOP")


def test_config_is_frozen():
    config = GenerationConfig()

    with pytest.raises(Exception):
        config.temperature = 0.1
