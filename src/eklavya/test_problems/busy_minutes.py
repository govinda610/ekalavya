"""Total time covered by meetings."""
from ._topics import SEARCH

TITLE, LEVEL, TOPIC, MINUTES = "Busy minutes", 2, SEARCH, 14
STATEMENT = """You get your meetings as rows `[start, end]` in minutes, in any order. They may overlap. Return in how many minutes you
are in at least one meeting."""
PARAMS, RETURNS = [("meetings", "int[][]")], "int"
LIMITS = ["1 to 100 000 meetings, with 0 ≤ start < end ≤ 1 000 000 000"]
SAMPLES = [[[[30, 60], [0, 10], [50, 90]]]]
WHY = "0 to 10 is 10 minutes, 30 to 90 is 60 minutes."
IDEA = "Sort by start. Then one pass is enough: keep the end of the time covered so far and add only what a meeting has beyond it. A meeting inside another adds nothing."


def solve(meetings):
    total, covered = 0, 0
    for start, end in sorted(meetings):
        total += max(0, end - max(start, covered))
        covered = max(covered, end)
    return total


def slow(meetings):
    points = sorted({t for m in meetings for t in m})
    return sum(b - a for a, b in zip(points, points[1:]) if any(s <= a and b <= e for s, e in meetings))


def edges():
    return [[[[0, 1]]], [[[0, 100], [10, 20], [30, 40]]], [[[0, 10], [10, 20]]], [[[5, 6], [5, 6]]], [[[1, 5], [2, 3], [4, 9]]]]


def small(r):
    return [[[s := r.randint(0, 50), s + r.randint(1, 15)] for _ in range(7)]]


def big(r):
    return [[[[s := r.randint(0, 10**9 - 5000), s + r.randint(1, 5000)] for _ in range(100_000)]]]
