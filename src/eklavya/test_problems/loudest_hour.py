"""The largest value in every window."""
from ._topics import STACKS

TITLE, LEVEL, TOPIC, MINUTES = "Loudest in every window", 4, STACKS, 25
STATEMENT = """A sensor gives one level per second. For every stretch of `k` seconds in a row, from the first to the last, return the highest level
in it."""
PARAMS, RETURNS = [("levels", "int[]"), ("k", "int")], "int[]"
LIMITS = ["1 to 200 000 levels from -1 000 000 to 1 000 000", "`k` is from 1 to the number of levels"]
SAMPLES = [[[1, 3, -1, 2, 5, 0], 3]]
WHY = "The windows are 1 3 -1, 3 -1 2, -1 2 5 and 2 5 0."
IDEA = "A level that is followed by a higher one can never be the answer again. Keep positions of falling levels in a deque: drop smaller ones at the back, drop the front when it leaves the window; the front is the answer."


def solve(levels, k):
    from collections import deque
    q, out = deque(), []
    for i, x in enumerate(levels):
        while q and levels[q[-1]] <= x:
            q.pop()
        q.append(i)
        if q[0] == i - k:
            q.popleft()
        if i >= k - 1:
            out.append(levels[q[0]])
    return out


def slow(levels, k):
    return [max(levels[i:i + k]) for i in range(len(levels) - k + 1)]


def edges():
    return [[[4], 1], [[4, 3, 2, 1], 2], [[1, 2, 3, 4], 2], [[2, 2, 2], 2], [[5, 1, 9], 3], [[5, 1, 9], 1]]


def small(r):
    a = [r.randint(-9, 9) for _ in range(r.randint(3, 15))]
    return [a, r.randint(1, len(a))]


def big(r):
    return [[[r.randint(-10**6, 10**6) for _ in range(200_000)], 100_000], [list(range(200_000, 0, -1)), 50_000]]
