"""Longest run of rising days."""
from ._topics import ARRAYS

TITLE, LEVEL, TOPIC, MINUTES = "Rising days", 1, ARRAYS, 8
STATEMENT = """A shop records how many orders it had each day. A *rising run* is a stretch of days in a row where every
day has more orders than the day before it. Return the length of the longest rising run. A single day is a run of length 1."""
PARAMS, RETURNS = [("orders", "int[]")], "int"
LIMITS = ["`orders` has 0 to 100 000 entries, each from 0 to 1 000 000 000", "with no days the answer is 0"]
SAMPLES = [[[3, 5, 9, 2, 4]], [[7, 7, 7]]]
WHY = "3, 5, 9 is a rising run of three days. In the second sample equal days do not rise."
IDEA = "One pass: keep the length of the run that ends today, set it back to 1 when today is not higher, and remember the largest."


def solve(orders):
    best = run = 0
    for i, x in enumerate(orders):
        run = run + 1 if i and x > orders[i - 1] else 1
        best = max(best, run)
    return best


def edges():
    return [[[]], [[4]], [[5, 4, 3, 2, 1]], [[1, 2, 3, 4, 5]], [[1, 2, 2, 3, 4, 5]]]


def small(r):
    return [[r.randint(0, 9) for _ in range(r.randint(5, 30))]]


def big(r):
    return [[[r.randint(0, 10**9) for _ in range(100_000)]], [list(range(100_000))]]
