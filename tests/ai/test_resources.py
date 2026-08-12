from riya.ai import cpu_percent, memory_usage, gpu_utilization


def test_cpu_percent():
    v = cpu_percent(0)
    assert isinstance(v, float)


def test_memory_usage():
    m = memory_usage()
    assert isinstance(m, dict)
    assert "total" in m and "used" in m


def test_gpu_utilization_type():
    g = gpu_utilization()
    assert (g is None) or isinstance(g, dict)
