"""Do every pair of neighbouring shifts overlap enough?"""
from ._topics import CORE

TITLE, LEVEL, TOPIC, MINUTES = "Handover time", 1, CORE, 10
STATEMENT = """The shifts of one day come as rows `[start, end]` in minutes, in the order they begin. Two shifts that follow each
other need at least `need` minutes in which both are at work. Return the positions (counting from 0) of all shifts that do not
have enough shared minutes with the shift right after them."""
PARAMS, RETURNS = [("shifts", "int[][]"), ("need", "int")], "int[]"
LIMITS = ["1 to 10 000 shifts, with 0 ≤ start < end ≤ 1 000 000, sorted by start", "`need` is from 1 to 1000"]
SAMPLES = [[[[0, 100], [90, 200], [150, 160], [200, 300]], 10]]
WHY = "Shifts 0 and 1 share 10 minutes and 1 and 2 share 10 minutes. Shift 2 ends at 160, before shift 3 begins."
IDEA = "Two stretches share `min(end) - max(start)` minutes. The second shift can end first, so use both ends."


def solve(shifts, need):
    return [i for i in range(len(shifts) - 1)
            if min(shifts[i][1], shifts[i + 1][1]) - max(shifts[i][0], shifts[i + 1][0]) < need]


def edges():
    return [[[[0, 5]], 1], [[[0, 10], [10, 20]], 1], [[[0, 100], [5, 8], [6, 200]], 3], [[[0, 9], [0, 9]], 9], [[[0, 9], [0, 9]], 10]]


def small(r):
    starts = sorted(r.randint(0, 100) for _ in range(6))
    return [[[s, s + r.randint(1, 40)] for s in starts], r.randint(1, 12)]


def big(r):
    starts = sorted(r.randint(0, 900_000) for _ in range(10_000))
    return [[[[s, s + r.randint(1, 900)] for s in starts], 60]]
