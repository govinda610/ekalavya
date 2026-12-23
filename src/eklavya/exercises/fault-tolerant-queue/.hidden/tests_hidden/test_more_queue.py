from workqueue.queue import WorkQueue


def test_waiting_for_something_already_done():
    q = WorkQueue()
    q.add("a"); q.complete(q.reserve(0)[1], 0)
    q.add("b", after=["a"])
    assert q.reserve(1)[0] == "b"


def test_waiting_for_something_already_dead():
    q = WorkQueue(max_tries=1)
    q.add("a"); q.fail(q.reserve(0)[1], 0)
    q.add("b", after=["a"])
    assert q.dead == ["a", "b"] and q.reserve(1) is None


def test_several_run_out_in_order():
    q = WorkQueue(visibility=10)
    for j in "abc":
        q.add(j)
    q.reserve(0); q.reserve(3); q.reserve(3)
    q.add("d")
    assert [q.reserve(50)[0] for _ in range(4)] == ["d", "a", "b", "c"]


def test_a_late_fail_does_not_use_up_a_try():
    q = WorkQueue(visibility=10, max_tries=2)
    q.add("a")
    _, old = q.reserve(0)
    _, new = q.reserve(10)
    assert q.fail(old, 11) is False and q.dead == []
    assert q.complete(new, 12) is True


def test_a_diamond_is_ready_once():
    q = WorkQueue()
    q.add("top"); q.add("l", after=["top"]); q.add("r", after=["top"]); q.add("end", after=["l", "r"])
    order, now = [], 0
    while (got := q.reserve(now)):
        order.append(got[0]); now += 1; q.complete(got[1], now)
    assert order == ["top", "l", "r", "end"]


def test_the_same_dependency_named_twice():
    q = WorkQueue()
    q.add("a"); q.add("b", after=["a", "a"])
    q.complete(q.reserve(0)[1], 0)
    assert q.reserve(0)[0] == "b"
