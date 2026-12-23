import pytest

from todo.engine import Engine
from tests.test_2_dependencies import make, states


def test_a_new_dependency_blocks_a_ready_item():
    e = make()
    e.depends("a", "b")
    assert e.get("a")["state"] == "blocked"


def test_depending_on_something_done_or_failed():
    e = make()
    e.start("a"); e.finish("a"); e.start("b"); e.fail("b")
    e.depends("c", "a"); e.depends("d", "b")
    assert states(e) == "done failed ready skipped"


def test_unknown_names_change_nothing():
    e = make()
    for call in (lambda: e.depends("a", "x"), lambda: e.depends("x", "a"), lambda: e.start("x"), lambda: e.retry("x")):
        with pytest.raises(KeyError):
            call()
    assert states(e) == "ready ready ready ready"


def test_a_long_chain():
    e = Engine()
    for i in range(400):
        e.add(str(i))
        if i:
            e.depends(str(i), str(i - 1))
    assert e.order() == [str(i) for i in range(400)]
    with pytest.raises(ValueError):
        e.depends("0", "399")
    e.start("0"); e.fail("0")
    assert e.get("399")["state"] == "skipped"


def test_negative_priorities_and_order_ignores_states():
    e = make()
    e.update("a", -1)
    e.start("b"); e.finish("b"); e.start("c"); e.fail("c")
    assert e.order() == ["b", "c", "d", "a"] and e.next() == "d"
