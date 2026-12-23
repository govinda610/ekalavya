import pytest

from todo.engine import Engine


def make(*edges, names="abcd"):
    e = Engine()
    for n in names:
        e.add(n)
    for name, on in edges:
        e.depends(name, on)
    return e


def states(e, names="abcd"):
    return " ".join(e.get(n)["state"] for n in names)


def test_blocked_until_everything_is_done():
    e = make(("c", "a"), ("c", "b"))
    assert states(e) == "ready ready blocked ready"
    e.start("a"); e.finish("a")
    assert states(e) == "done ready blocked ready"
    e.start("b"); e.finish("b")
    assert states(e) == "done done ready ready"


def test_only_allowed_moves():
    e = make(("b", "a"))
    for call in (lambda: e.start("b"), lambda: e.finish("a")):
        with pytest.raises(ValueError):
            call()
    e.start("a")
    for call in (lambda: e.start("a"), lambda: e.depends("a", "c")):
        with pytest.raises(ValueError):
            call()


@pytest.mark.concept("DS&A: recursion, backtracking, intro to graphs & BFS/DFS")
def test_no_circles():
    e = make(("b", "a"), ("c", "b"))
    for name, on in (("a", "c"), ("a", "a")):
        with pytest.raises(ValueError):
            e.depends(name, on)
    assert e.get("a")["state"] == "ready"
