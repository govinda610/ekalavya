"""Pairs that fill whole crates."""
from ._topics import ARRAYS

TITLE, LEVEL, TOPIC, MINUTES = "Pairs that fill a crate", 4, ARRAYS, 22
STATEMENT = """Return in how many ways you can choose two boxes (positions `i < j`) so that their weights together are a multiple of `size`."""
PARAMS, RETURNS = [("weights", "int[]"), ("size", "int")], "int"
WIDE = ("return",)
LIMITS = ["1 to 200 000 boxes of weight 0 to 1 000 000 000", "`size` is from 1 to 1 000 000 000"]
SAMPLES = [[[3, 7, 5, 10, 0], 5]]
WHY = "3 + 7, 5 + 10, 5 + 0 and 10 + 0."
IDEA = "Only the remainder matters. Go through the boxes and count the earlier ones with the remainder that is missing, `(-w) % size`: that handles remainder 0 as well."


def solve(weights, size):
    seen, pairs = {}, 0
    for w in weights:
        pairs += seen.get(-w % size, 0)
        seen[w % size] = seen.get(w % size, 0) + 1
    return pairs


def slow(weights, size):
    return sum((a + b) % size == 0 for i, a in enumerate(weights) for b in weights[i + 1:])


def edges():
    return [[[1], 1], [[1, 1], 1], [[0, 0, 0], 7], [[2, 2, 2], 4], [[1, 2, 3], 10**9], [[5, 5], 3]]


def small(r):
    return [[r.randint(0, 30) for _ in range(r.randint(3, 15))], r.randint(1, 9)]


def big(r):
    return [[[r.randint(0, 10**9) for _ in range(200_000)], 60], [[4] * 200_000, 8]]
