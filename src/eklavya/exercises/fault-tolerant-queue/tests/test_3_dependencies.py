import pytest

from workqueue.queue import WorkQueue


def test_waits_for_all_of_them():
    q = WorkQueue()
    q.add("report", after=["load", "clean"]); q.add("load"); q.add("clean")
    (a, ra), (b, rb) = q.reserve(0), q.reserve(0)
    assert (a, b) == ("load", "clean") and q.reserve(0) is None
    q.complete(ra, 1)
    assert q.reserve(1) is None
    q.complete(rb, 2)
    assert q.reserve(2)[0] == "report"


def test_a_dead_job_takes_the_waiting_ones_with_it():
    q = WorkQueue(max_tries=1)
    q.add("a"); q.add("c", after=["b"]); q.add("b", after=["a"]); q.add("free")
    q.fail(q.reserve(0)[1], 1)
    assert q.dead == ["a", "c", "b"] and q.reserve(2)[0] == "free" and q.reserve(2) is None


@pytest.mark.concept("DS&A: linked lists, stacks, queues")
def test_circles_are_refused():
    q = WorkQueue()
    q.add("a", after=["b"]); q.add("b", after=["c"])
    with pytest.raises(ValueError):
        q.add("c", after=["a"])
    with pytest.raises(ValueError):
        q.add("x", after=["x"])
    with pytest.raises(ValueError):
        q.add("a")
    q.add("c")                         # the refused one left nothing behind
    assert q.reserve(0)[0] == "c"
