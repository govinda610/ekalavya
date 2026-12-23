from workqueue.queue import WorkQueue


def test_first_in_first_out():
    q = WorkQueue()
    q.add("a"); q.add("b")
    (a, ra), (b, rb) = q.reserve(0), q.reserve(0)
    assert (a, b) == ("a", "b") and ra != rb and q.reserve(0) is None
    assert q.complete(ra, 1) and q.complete(rb, 1) and q.reserve(2) is None


def test_a_receipt_works_once():
    q = WorkQueue()
    q.add("a")
    _, receipt = q.reserve(0)
    assert q.complete(receipt, 1) is True and q.complete(receipt, 1) is False
    assert q.complete("nonsense", 1) is False
