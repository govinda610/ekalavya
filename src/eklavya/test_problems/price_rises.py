"""Many range changes, then the result."""
from ._topics import ARRAYS

TITLE, LEVEL, TOPIC, MINUTES = "Price changes", 3, ARRAYS, 16
STATEMENT = """A shop has `n` items in a row, numbered from 0, all at price 0. Each change is a row `[first, last, amount]` and adds `amount`
(which may be negative) to every item from `first` to `last`, both included. Return the prices after all changes."""
PARAMS, RETURNS = [("n", "int"), ("changes", "int[][]")], "int[]"
LIMITS = ["`n` is from 1 to 100 000", "1 to 50 000 changes, with amounts from -1000 to 1000"]
SAMPLES = [[5, [[0, 2, 10], [1, 4, -3]]]]
WHY = "Items 1 and 2 get both changes."
IDEA = "Write each change only at its two ends: `+amount` at `first`, `-amount` just after `last`. A running sum over the row then gives all prices."


def solve(n, changes):
    diff = [0] * (n + 1)
    for a, b, x in changes:
        diff[a] += x
        diff[b + 1] -= x
    out, now = [], 0
    for d in diff[:n]:
        now += d
        out.append(now)
    return out


def slow(n, changes):
    out = [0] * n
    for a, b, x in changes:
        for i in range(a, b + 1):
            out[i] += x
    return out


def edges():
    return [[1, [[0, 0, 5]]], [3, [[0, 2, 1], [0, 2, -1]]], [4, [[3, 3, 7]]], [4, [[0, 0, 7], [1, 1, 7]]]]


def small(r):
    n = r.randint(3, 10)
    return [n, [[a := r.randrange(n), r.randrange(a, n), r.randint(-9, 9)] for _ in range(5)]]


def big(r):
    n = 100_000
    return [[n, [[a := r.randrange(n // 2), r.randrange(a, n), r.randint(-1000, 1000)] for _ in range(50_000)]]]
