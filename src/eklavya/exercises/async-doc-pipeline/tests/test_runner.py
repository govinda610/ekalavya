import pytest

from fakes.model import FakeModel, FakeSleep
from pipeline.runner import summarise_all


async def test_results_come_back_in_order():
    results = await summarise_all(["c", "a", "b"], FakeModel())
    assert [r.summary for r in results] == ["sum:c", "sum:a", "sum:b"]
    assert all(r.tries == 1 for r in results)


async def test_never_more_than_limit_and_uses_all_places():
    model = FakeModel()
    await summarise_all([str(i) for i in range(20)], model, limit=4)
    assert model.most_in_flight == 4, f"{model.most_in_flight} calls were in flight, the limit is 4"


async def test_a_failed_call_is_retried_after_waiting():
    model, sleep = FakeModel({"a": ["error", "error", "ok"]}), FakeSleep()
    [r] = await summarise_all(["a"], model, sleep=sleep)
    assert r.summary == "sum:a" and r.tries == 3 and sleep.waits == [0.5, 1.0]


async def test_one_hopeless_document_does_not_stop_the_others():
    model, sleep = FakeModel({"bad": ["error"] * 9}), FakeSleep()
    results = await summarise_all(["x", "bad", "y"], model, sleep=sleep)
    assert [r.summary for r in results] == ["sum:x", None, "sum:y"]
    assert results[1].error == "overloaded" and results[1].tries == 3
    assert model.calls.count("bad") == 3


async def test_a_call_that_hangs_is_given_up():
    model, sleep = FakeModel({"slow": ["hang", "ok"]}), FakeSleep()
    [r] = await summarise_all(["slow"], model, timeout=0.02, sleep=sleep)
    assert r.summary == "sum:slow" and r.tries == 2


async def test_a_bug_is_not_hidden():
    with pytest.raises(KeyError):
        await summarise_all(["a"], FakeModel({"a": ["bug"]}))
