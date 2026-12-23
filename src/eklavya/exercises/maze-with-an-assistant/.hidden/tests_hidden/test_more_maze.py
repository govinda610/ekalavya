from maze.grid import ARROWS, Grid
from maze.show import draw
from maze.solver import solve


def test_every_step_is_allowed():
    maze = "S.>.c\n.#.#v\na#.#.\n.#B#C\n.b..E"
    grid = Grid.parse(maze)
    path, keys = solve(grid), set()
    assert path[0] == grid.find("S") and path[-1] == grid.find("E")
    for (r, c), (y, x) in zip(path, path[1:]):
        step, here, there = (y - r, x - c), grid.cell(r, c), grid.cell(y, x)
        assert abs(step[0]) + abs(step[1]) == 1 and there != "#"
        assert here not in ARROWS or ARROWS[here] == step
        if there.islower() and there not in ARROWS:
            keys.add(there)
        assert not there.isupper() or there in "SE" or there.lower() in keys


def test_the_letter_v_is_an_arrow_not_a_key():
    assert solve(Grid.parse("vSVE")) is None


def test_rows_of_different_length():
    assert len(solve(Grid.parse("S\n..\n.\n....E"))) == 8


def test_a_key_behind_its_own_door():
    assert solve(Grid.parse("SAa\n##E")) is None


def test_drawing_keeps_marks():
    grid = Grid.parse("S>.aE")
    assert draw(grid, solve(grid)) == "S>*aE"
