from riya.ai.metrics import Metrics


def test_metrics_counters_and_timing():
    m = Metrics()
    assert m.get_counter("x") == 0
    m.incr("x")
    m.incr("x", 2)
    assert m.get_counter("x") == 3

    with m.time("op"):
        pass

    assert isinstance(m.get_timings("op"), list)
