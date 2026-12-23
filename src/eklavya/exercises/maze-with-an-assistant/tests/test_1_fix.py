import pytest

from maze.grid import Grid
from maze.show import draw
from maze.solver import solve


def test_the_shortest_way_is_found():
    maze = """
S....
.###.
....E
"""
    assert len(solve(Grid.parse(maze))) == 7
    assert len(solve(Grid.parse("S...\n....\n....\nE..."))) == 4, "there is a shorter way"


def test_no_way():
    assert solve(Grid.parse("S#E")) is None


def test_the_edge_of_the_maze_is_wall():
    grid = Grid.parse("#S\n..\nE#")
    assert grid.cell(-1, 0) == "#" and grid.cell(0, -1) == "#", "the maze must not wrap around"


def test_parsing():
    assert Grid.parse("\n\nS.\n  E\n\n").rows == ("S.", "  E")
    for bad in ("S..", "E..", "SS.E", "S.EE"):
        with pytest.raises(ValueError):
            Grid.parse(bad)


def test_drawing():
    grid = Grid.parse("S.\n#.\n#E")
    assert draw(grid, solve(grid)) == "S*\n#*\n#E"
