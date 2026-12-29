"""Pairs that live close together."""
from ._topics import SEARCH

TITLE, LEVEL, TOPIC, MINUTES = "Neighbours", 4, SEARCH, 20
STATEMENT = """People live along one road; `homes` has their positions in any order, and several may share one. Return how many pairs of people live
at most `far` metres apart."""
PARAMS, RETURNS = [("homes", "int[]"), ("far", "int")], "int"
WIDE = ("return",)
LIMITS = ["1 to 200 000 people at positions 0 to 1 000 000 000", "`far` is from 0 to 1 000 000 000"]
SAMPLES = [[[10, 1, 4, 4], 3]]
WHY = "1 with each 4, and the two at 4 with each other."
IDEA = "Sort. For each person count those before them within reach: the left end of that group only moves right, so two pointers do it in one pass."


def solve(homes, far):
    homes, left, pairs = sorted(homes), 0, 0
    for right, h in enumerate(homes):
        while h - homes[left] > far:
            left += 1
        pairs += right - left
    return pairs


def slow(homes, far):
    return sum(abs(a - b) <= far for i, a in enumerate(homes) for b in homes[i + 1:])


def edges():
    return [[[5], 0], [[5, 5], 0], [[5, 6], 0], [[0, 10**9], 10**9], [[3, 1, 2], 1], [[7, 7, 7, 7], 5]]


def small(r):
    return [[r.randint(0, 30) for _ in range(r.randint(3, 12))], r.randint(0, 8)]


def big(r):
    return [[[r.randint(0, 10**9) for _ in range(200_000)], 5 * 10**8], [[1] * 200_000, 0]]
