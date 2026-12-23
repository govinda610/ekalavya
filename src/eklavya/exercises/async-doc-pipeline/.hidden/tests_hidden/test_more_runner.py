import asyncio

from fakes.model import FakeModel, FakeSleep
from pipeline.runner import summarise_all


async def test_waiting_does_not_hold_a_place():
    order = []
    released = asyncio.Event()

    async def sleep(_seconds):
        await released.wait()

    class Model(FakeModel):
        async def __call__(self, doc):
            order.append(doc)
            if doc == "last":
                released.set()
            return await super().__call__(doc)

    results = await asyncio.wait_for(
        summarise_all(["bad", "b", "c", "last"], Model({"bad": ["error", "ok"]}), limit=1, sleep=sleep), 2)
    assert [r.summary for r in results] == ["sum:bad", "sum:b", "sum:c", "sum:last"]


async def test_a_hanging_call_frees_its_place_and_reports_the_timeout():
    model = FakeModel({"h": ["hang"] * 2})
    results = await asyncio.wait_for(
        summarise_all(["h", "a", "b"], model, limit=1, attempts=2, timeout=0.02, sleep=FakeSleep()), 2)
    assert results[0].summary is None and "timed out" in results[0].error
    assert [r.summary for r in results[1:]] == ["sum:a", "sum:b"] and model.in_flight == 0


async def test_no_wait_after_the_last_try_and_no_documents():
    sleep = FakeSleep()
    await summarise_all(["a"], FakeModel({"a": ["error"] * 5}), attempts=2, sleep=sleep)
    assert sleep.waits == [0.5]
    assert await summarise_all([], FakeModel()) == []


async def test_the_same_document_twice_gives_two_results():
    results = await summarise_all(["a", "a"], FakeModel())
    assert [r.summary for r in results] == ["sum:a", "sum:a"]
