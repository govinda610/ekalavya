import pytest

from tests.test_2_dependencies import make, states


def test_retry_undoes_only_its_own_damage():
    e = make(("c", "a"), ("d", "a"), ("d", "b"))
    for name in "ab":
        e.start(name); e.fail(name)
    assert states(e) == "failed failed skipped skipped"
    e.retry("a")
    assert states(e) == "ready failed blocked skipped"
    with pytest.raises(ValueError):
        e.retry("a")


def test_order():
    e = make(("a", "d"))
    e.update("c", 2)
    e.start("c")
    assert e.order() == ["c", "b", "d", "a"]
