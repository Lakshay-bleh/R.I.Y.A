from riya.ai.hardware import detect_gpus, has_gpu


def test_detect_gpus_returns_list():
    g = detect_gpus()
    assert isinstance(g, list)


def test_has_gpu_boolean():
    assert isinstance(has_gpu(), bool)
