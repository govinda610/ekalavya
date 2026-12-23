from todo.engine import Engine
from tests.test_2_dependencies import make, states


def test_a_failure_spreads():
    e = make(("b", "a"), ("c", "b"))
    e.start("a"); e.fail("a")
    assert states(e) == "failed skipped skipped ready"


def test_next():
    e = Engine()
    for name, priority in (("low", 1), ("high", 5), ("also", 5), ("later", 9)):
        e.add(name, priority)
    e.depends("later", "low")
    assert e.next() == "high"
    e.start("high")
    assert e.next() == "also"
    e.start("also")
    assert e.next() == "low"
    e.start("low"); e.finish("low")
    assert e.next() == "later"
    e.start("later")
    assert e.next() is None
