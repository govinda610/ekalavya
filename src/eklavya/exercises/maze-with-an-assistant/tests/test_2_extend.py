import pytest

from maze.grid import Grid
from maze.solver import solve


def test_one_way_cells():
    assert solve(Grid.parse("S<E")) is None and len(solve(Grid.parse("S>E"))) == 3
    assert len(solve(Grid.parse("S<E\n.#.\n..."))) == 7


@pytest.mark.concept("DS&A: recursion, backtracking, intro to graphs & BFS/DFS")
def test_a_door_needs_its_key():
    assert solve(Grid.parse("SAE")) is None
    path = solve(Grid.parse("aSAE"))
    assert path == [(0, 1), (0, 0), (0, 1), (0, 2), (0, 3)], "fetch the key, come back, go through the door"


def test_two_keys():
    maze = "b.S.a\n##B##\n##A##\n##E##"
    assert len(solve(Grid.parse(maze))) == 12
