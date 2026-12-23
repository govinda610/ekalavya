import time

import pytest

from maze.grid import Grid
from maze.solver import solve


@pytest.mark.concept("Big-O notation and complexity analysis")
def test_a_large_open_maze():
    n = 260
    rows = ["." * n for _ in range(n)]
    rows[0] = "S" + rows[0][1:]
    rows[-1] = rows[-1][:-1] + "E"
    grid = Grid.parse("\n".join(rows))
    start = time.perf_counter()
    path = solve(grid)
    assert len(path) == 2 * n - 1
    assert time.perf_counter() - start < 3, "too slow: what do you copy at every step?"
