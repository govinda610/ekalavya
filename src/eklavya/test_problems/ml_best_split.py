"""The best split of one feature."""
from . import _topics

ML = True
TOPIC = _topics.ML
TITLE, LEVEL, MINUTES = "The best split", 4, 28
STATEMENT = """One step of growing a decision tree. Each example has a number `x[i]` and a class `y[i]`. A split at `t` sends examples with `x ≤ t` to the left
and the others to the right; neither side may be empty. The Gini impurity of a side is `1 - Σ share²` over its classes. The value of a split
is the average impurity of the two sides, weighted by their sizes. Candidates for `t` are the values in `x` themselves. Return `[t, value]` for the
lowest value; of equal ones (closer than 0.000000001) the smallest `t`. If no split is possible, return an empty list."""
PARAMS, RETURNS = [("x", "float[]"), ("y", "int[]")], "float[]"
LIMITS = ["1 to 50 000 examples; classes are from 0 to 9"]
SAMPLES = [[[1.0, 2.0, 3.0, 4.0], [0, 0, 1, 1]]]
WHY = "At 2.0 both sides are pure, so the value is 0."
IDEA = "Sort by `x` and move one example at a time from right to left, updating the class counts. Only stop to measure where the next value is different; counting both sides again for every candidate is too slow."


def solve(x, y):
    order, n = sorted(range(len(x)), key=x.__getitem__), len(x)
    left, right, best = [0] * 10, [0] * 10, None
    for c in y:
        right[c] += 1
    for k, i in enumerate(order[:-1], 1):
        left[y[i]] += 1
        right[y[i]] -= 1
        if x[order[k]] == x[i]:
            continue
        value = (k - sum(c * c for c in left) / k + n - k - sum(c * c for c in right) / (n - k)) / n
        if best is None or value < best[1] - 1e-9:
            best = [x[i], value]
    return best or []


def slow(x, y):
    def gini(side):
        return 1 - sum((side.count(c) / len(side)) ** 2 for c in range(10))
    best = None
    for t in sorted(set(x))[:-1]:
        a, b = [c for v, c in zip(x, y) if v <= t], [c for v, c in zip(x, y) if v > t]
        value = (len(a) * gini(a) + len(b) * gini(b)) / len(x)
        if best is None or value < best[1] - 1e-9:
            best = [t, value]
    return best or []


def edges():
    return [[[1.0], [0]], [[2.0, 2.0], [0, 1]], [[1.0, 2.0], [1, 1]], [[3.0, 1.0, 2.0], [1, 0, 1]], [[1.0, 1.0, 2.0], [0, 1, 1]]]


def small(r):
    n = r.randint(4, 10)
    return [[float(r.randint(0, 6)) for _ in range(n)], [r.randint(0, 2) for _ in range(n)]]


def big(r):
    xs = [round(r.random() * 1000, 3) for _ in range(50_000)]
    return [[xs, [int(v > 400) if r.random() > .2 else r.randint(0, 9) for v in xs]]]
