"""Bug: a moving average."""
from ._topics import ARRAYS

TITLE, LEVEL, TOPIC, MINUTES = "Repair: the moving average", 2, ARRAYS, 12
STATEMENT = """The function should return the average of every `k` values in a row, from the first group to the last. It gives wrong numbers, and for
long lists it is too slow. Repair both."""
PARAMS, RETURNS = [("values", "int[]"), ("k", "int")], "float[]"
LIMITS = ["1 to 200 000 values from -1000 to 1000", "`k` is from 1 to the number of values"]
SAMPLES = [[[4, 8, 6, 2], 2]]
WHY = "4 and 8, 8 and 6, 6 and 2."
IDEA = "There are `n - k + 1` groups, the last included. For speed keep the sum: add the value that comes in and take away the one that leaves."
BROKEN = """
def solution(values: list[int], k: int) -> list[float]:
    out = []
    for i in range(len(values) - k):
        total = 0
        for x in values[i:i + k]:
            total += x
        out.append(total // k)
    return out
"""


def solve(values, k):
    total = sum(values[:k])
    out = [total / k]
    for i in range(k, len(values)):
        total += values[i] - values[i - k]
        out.append(total / k)
    return out


def slow(values, k):
    return [sum(values[i:i + k]) / k for i in range(len(values) - k + 1)]


def edges():
    return [[[5], 1], [[1, 2], 2], [[1, 2], 1], [[-3, -4, -4], 2], [[0, 0, 1], 3]]


def small(r):
    a = [r.randint(-20, 20) for _ in range(r.randint(3, 12))]
    return [a, r.randint(1, len(a))]


def big(r):
    return [[[r.randint(-1000, 1000) for _ in range(200_000)], 100_000]]
