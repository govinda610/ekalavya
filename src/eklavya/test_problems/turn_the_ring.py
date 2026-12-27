"""Rotate the border of a grid."""
from ._topics import ARRAYS

TITLE, LEVEL, TOPIC, MINUTES = "Turn the ring", 3, ARRAYS, 22
STATEMENT = """The outer ring of a grid is its first row, last column, last row and first column. Move every number in that ring `k` places
clockwise along the ring. The numbers inside stay where they are. Return the new grid."""
PARAMS, RETURNS = [("grid", "int[][]"), ("k", "int")], "int[][]"
LIMITS = ["2 to 300 rows and 2 to 300 columns", "`k` is from 0 to 1 000 000 000"]
SAMPLES = [[[[1, 2, 3], [4, 5, 6], [7, 8, 9]], 1]]
WHY = "The ring, clockwise from the top left, is 1 2 3 6 9 8 7 4. One place on, 4 is in the corner and 1 comes after it."
IDEA = "Write down the list of ring positions once, clockwise. Read the values, turn that list by `k % length`, write them back. Turning step by step is far too slow for a large `k`."


def solve(grid, k):
    rows, cols = len(grid), len(grid[0])
    ring = ([(0, c) for c in range(cols)] + [(r, cols - 1) for r in range(1, rows)]
            + [(rows - 1, c) for c in range(cols - 2, -1, -1)] + [(r, 0) for r in range(rows - 2, 0, -1)])
    values = [grid[r][c] for r, c in ring]
    out = [row[:] for row in grid]
    for i, (r, c) in enumerate(ring):
        out[r][c] = values[(i - k) % len(ring)]
    return out


def slow(grid, k):
    for _ in range(k):
        grid = solve(grid, 1)
    return grid


def edges():
    return [[[[1, 2], [3, 4]], 0], [[[1, 2], [3, 4]], 1], [[[1, 2], [3, 4]], 5], [[[1, 2, 3, 4], [5, 6, 7, 8]], 3],
            [[[1, 2], [3, 4], [5, 6]], 2]]


def small(r):
    cols = r.randint(2, 5)
    return [[[r.randint(0, 9) for _ in range(cols)] for _ in range(r.randint(2, 5))], r.randint(0, 20)]


def big(r):
    return [[[[r.randint(0, 9) for _ in range(300)] for _ in range(300)], 10**9 - 7]]
