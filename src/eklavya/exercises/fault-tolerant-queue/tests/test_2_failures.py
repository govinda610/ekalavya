import pytest

from workqueue.queue import WorkQueue


@pytest.mark.concept("Distributed systems: consensus (Raft), replication, CAP theorem, fault tolerance, sharding")
def test_a_crashed_workers_job_comes_back():
    q = WorkQueue(visibility=10)
    q.add("a")
    _, old = q.reserve(0)
    assert q.reserve(9) is None
    job, new = q.reserve(10)
    assert job == "a" and new != old
    assert q.complete(old, 11) is False, "the first worker was too late, the job belongs to somebody else now"
    assert q.complete(new, 11) is True


def test_a_failed_job_goes_to_the_end():
    q = WorkQueue()
    q.add("a"); q.add("b")
    _, receipt = q.reserve(0)
    assert q.fail(receipt, 1) is True
    assert [q.reserve(2)[0], q.reserve(2)[0]] == ["b", "a"]


def test_dead_after_max_tries_however_they_ended():
    q = WorkQueue(visibility=10, max_tries=2)
    q.add("a")
    q.reserve(0)                       # runs out
    _, receipt = q.reserve(20)
    q.fail(receipt, 21)
    assert q.reserve(22) is None and q.dead == ["a"]


def test_the_last_try_can_still_succeed():
    q = WorkQueue(max_tries=1)
    q.add("a")
    assert q.complete(q.reserve(0)[1], 5) and q.dead == []
