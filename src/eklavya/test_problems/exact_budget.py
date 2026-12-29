"""Stretches of days with an exact sum."""
from ._topics import ARRAYS

TITLE, LEVEL, TOPIC, MINUTES = "Exactly on budget", 4, ARRAYS, 22
STATEMENT = """An account changes by `moves[i]` on day `i`; moves can be negative. Return how many stretches of one or more days in a row add up to
exactly `goal`."""
PARAMS, RETURNS = [("moves", "int[]"), ("goal", "int")], "int"
WIDE = ("return",)
LIMITS = ["1 to 200 000 days with moves from -10 000 to 10 000", "`goal` is from -1 000 000 000 to 1 000 000 000"]
SAMPLES = [[[1, 2, -2, 2, 1], 3]]
WHY = "Days 0 to 1, days 0 to 3, days 1 to 4 and days 3 to 4."
IDEA = "The sum of a stretch is the difference of two running totals. For each day count how many earlier totals equal `total - goal`, and start with one total of 0. A moving window does not work here, because the moves can be negative."


def solve(moves, goal):
    seen, total, found = {0: 1}, 0, 0
    for x in moves:
        total += x
        found += seen.get(total - goal, 0)
        seen[total] = seen.get(total, 0) + 1
    return found


def slow(moves, goal):
    found = 0
    for i in range(len(moves)):
        total = 0
        for x in moves[i:]:
            total += x
            found += total == goal
    return found


def edges():
    return [[[3], 3], [[3], 0], [[0, 0, 0], 0], [[1, -1, 1, -1], 0], [[-5, -5], -5], [[1, 2, 3], 7]]


def small(r):
    return [[r.randint(-4, 4) for _ in range(r.randint(4, 15))], r.randint(-3, 5)]


def big(r):
    return [[[r.randint(-10_000, 10_000) for _ in range(200_000)], 12_345], [[0] * 200_000, 0]]
