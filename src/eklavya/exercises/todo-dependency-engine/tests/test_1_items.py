import pytest

from todo.engine import Engine


def test_add_get_update():
    e = Engine()
    e.add("a", 3); e.add("b")
    assert e.get("a") == {"name": "a", "priority": 3, "state": "ready"} and e.get("b")["priority"] == 0
    e.update("a", 1)
    assert e.get("a")["priority"] == 1


def test_mistakes():
    e = Engine()
    e.add("a")
    with pytest.raises(ValueError):
        e.add("a")
    for call in (lambda: e.get("x"), lambda: e.update("x", 1)):
        with pytest.raises(KeyError):
            call()
