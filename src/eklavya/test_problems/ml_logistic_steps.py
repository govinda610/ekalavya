"""Gradient descent for logistic regression."""
from . import _topics

ML = True
TOPIC = _topics.ML
TITLE, LEVEL, MINUTES = "Logistic regression, step by step", 3, 25
STATEMENT = """Train logistic regression without a library. Start with all weights and the bias at 0. In each of `steps` steps:

1. for every row work out `p = 1 / (1 + e^(-(w·x + b)))`;
2. the gradient of a weight is the average over the rows of `(p - y) * x`, the gradient of the bias the average of `(p - y)`;
3. subtract `rate` times its gradient from every weight and from the bias, all at once.

Return the weights in order, followed by the bias."""
PARAMS, RETURNS = [("rows", "float[][]"), ("y", "int[]"), ("rate", "float"), ("steps", "int")], "float[]"
LIMITS = ["1 to 500 rows with 1 to 5 numbers from -5 to 5", "`y` holds 0 and 1", "`steps` is from 0 to 200"]
SAMPLES = [[[[1.0], [-1.0]], [1, 0], 0.5, 1]]
WHY = "Every p is 0.5. The gradient of the weight is (-0.5 x 1 + 0.5 x -1) / 2 = -0.5, that of the bias is 0."
IDEA = "Work out all p with the old weights, then all gradients, and only then change anything. Divide by the number of rows."


def solve(rows, y, rate, steps):
    from math import exp
    n, w, b = len(rows), [0.0] * len(rows[0]), 0.0
    for _ in range(steps):
        off = [1 / (1 + exp(-(sum(a * v for a, v in zip(w, x)) + b))) - t for x, t in zip(rows, y)]
        w = [v - rate * sum(e * x[j] for e, x in zip(off, rows)) / n for j, v in enumerate(w)]
        b -= rate * sum(off) / n
    return [*w, b]


def edges():
    return [[[[2.0]], [1], 0.1, 0], [[[2.0]], [1], 0.1, 1], [[[2.0]], [1], 0.1, 3], [[[1.0, 0.0], [0.0, 1.0]], [1, 0], 1.0, 5]]


def small(r):
    return [[[round(r.uniform(-3, 3), 2) for _ in range(2)] for _ in range(6)], [r.randint(0, 1) for _ in range(6)], 0.3, r.randint(2, 10)]


def big(r):
    return [[[[round(r.uniform(-5, 5), 3) for _ in range(5)] for _ in range(500)], [r.randint(0, 1) for _ in range(500)], 0.1, 200]]
