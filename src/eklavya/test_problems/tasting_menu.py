"""Longest stretch with few kinds."""
from ._topics import ARRAYS

TITLE, LEVEL, TOPIC, MINUTES = "At most k kinds", 3, ARRAYS, 18
STATEMENT = """Dishes come past on a belt; each has a kind, given as a number. You choose where to start and where to stop and take every
dish in between. You want at most `k` different kinds. Return the largest number of dishes you can take."""
PARAMS, RETURNS = [("kinds", "int[]"), ("k", "int")], "int"
LIMITS = ["1 to 200 000 dishes; kinds are from 0 to 1 000 000 000", "`k` is from 0 to 200 000"]
SAMPLES = [[[1, 2, 1, 3, 3, 1, 2], 2]]
WHY = "1, 3, 3, 1 has two kinds and four dishes."
IDEA = "Two ends that only move right. Take the next dish in, and while there are too many kinds let dishes go at the left. Remove a kind from the counts when it reaches zero."


def solve(kinds, k):
    count, left, best = {}, 0, 0
    for right, x in enumerate(kinds):
        count[x] = count.get(x, 0) + 1
        while len(count) > k:
            y = kinds[left]
            count[y] -= 1
            if not count[y]:
                del count[y]
            left += 1
        best = max(best, right - left + 1)
    return best


def slow(kinds, k):
    best = 0
    for i in range(len(kinds)):
        seen = set()
        for j in range(i, len(kinds)):
            seen.add(kinds[j])
            if len(seen) > k:
                break
            best = max(best, j - i + 1)
    return best


def edges():
    return [[[1], 0], [[1], 1], [[1, 2, 3], 1], [[1, 1, 1], 1], [[1, 2, 3], 9], [[5, 5, 6, 6, 6, 5, 7], 2]]


def small(r):
    return [[r.randint(1, 4) for _ in range(r.randint(3, 15))], r.randint(1, 3)]


def big(r):
    return [[[r.randint(1, 60) for _ in range(200_000)], 59], [[r.randint(1, 10**9) for _ in range(200_000)], 100_000]]
