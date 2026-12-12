import time

from riya.tools.parallel import ParallelToolExecutor


class FakeExecutor:

    def execute(self, name, *args, **kwargs):
        if name == "fail":
            raise RuntimeError("boom")

        if name == "slow":
            time.sleep(0.5)  # long enough that a busy CI machine's scheduling noise can't decide the result

        return {
            "tool": name,
            "args": args,
            "kwargs": kwargs,
        }


def test_parallel_empty():
    executor = ParallelToolExecutor(FakeExecutor())

    assert executor.execute([]) == []


def test_parallel_preserves_order():
    executor = ParallelToolExecutor(FakeExecutor())

    result = executor.execute(
        [
            "first",
            "second",
            "third",
        ],
        max_workers=3,
    )

    assert [item["tool"] for item in result] == [
        "first",
        "second",
        "third",
    ]


def test_parallel_supports_arguments():
    executor = ParallelToolExecutor(FakeExecutor())

    result = executor.execute(
        [
            ("test", (1, 2), {"hello": "world"}),
        ]
    )

    assert result[0]["tool"] == "test"
    assert result[0]["args"] == (1, 2)
    assert result[0]["kwargs"] == {"hello": "world"}


def test_parallel_runs_concurrently():
    executor = ParallelToolExecutor(FakeExecutor())

    started = time.monotonic()

    result = executor.execute(
        [
            "slow",
            "slow",
            "slow",
        ],
        max_workers=3,
    )

    elapsed = time.monotonic() - started

    assert len(result) == 3
    assert elapsed < 1.2  # one after another would take 1.5 s


def test_parallel_handles_failure():
    executor = ParallelToolExecutor(FakeExecutor())

    result = executor.execute(
        [
            "first",
            "fail",
            "third",
        ],
        max_workers=3,
    )

    assert len(result) == 3
    assert result[0]["tool"] == "first"
    assert result[1].success is False
    assert result[2]["tool"] == "third"


def test_parallel_invalid_worker_count():
    executor = ParallelToolExecutor(FakeExecutor())

    for value in [0, -1, True, "3"]:
        try:
            executor.execute(
                ["test"],
                max_workers=value,
            )
        except ValueError:
            pass
        else:
            raise AssertionError(
                "Expected ValueError"
            )