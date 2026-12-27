"""k nearest neighbours."""
from . import _topics

ML = True
TOPIC = _topics.ML
TITLE, LEVEL, MINUTES = "Nearest neighbours", 2, 20
STATEMENT = """Write k-nearest-neighbours without a library. `points` are the known examples, one per row, and `labels` their classes. For every row
of `queries` find the `k` known points at the smallest straight-line (Euclidean) distance; of equal distances the one earlier in `points`
is nearer. The answer is the class most of them have; if classes are tied, the lowest class number. Return one class per query."""
PARAMS, RETURNS = [("points", "float[][]"), ("labels", "int[]"), ("queries", "float[][]"), ("k", "int")], "int[]"
LIMITS = ["1 to 1000 points and 1 to 100 queries with 1 to 5 numbers each", "`k` is from 1 to the number of points"]
SAMPLES = [[[[0.0, 0.0], [1.0, 1.0], [5.0, 5.0]], [0, 0, 1], [[0.5, 0.5], [6.0, 6.0]], 1]]
WHY = "The first query is close to the points of class 0, the second is closest to (5, 5)."
IDEA = "Compare squared distances: the root does not change the order. Sort positions by `(distance, position)`, take `k`, count, and settle ties with `min` over `(-count, class)`."


def solve(points, labels, queries, k):
    out = []
    for q in queries:
        near = sorted(range(len(points)), key=lambda i: (sum((a - b) ** 2 for a, b in zip(points[i], q)), i))[:k]
        count = {}
        for i in near:
            count[labels[i]] = count.get(labels[i], 0) + 1
        out.append(min(count, key=lambda c: (-count[c], c)))
    return out


def edges():
    return [[[[1.0]], [4], [[9.0]], 1], [[[0.0], [2.0]], [1, 0], [[1.0]], 1], [[[0.0], [2.0]], [1, 0], [[1.0]], 2],
            [[[0.0], [0.0], [0.0], [9.0]], [2, 1, 1, 2], [[0.0]], 4]]


def small(r):
    n = r.randint(4, 10)
    return [[[float(r.randint(0, 6)), float(r.randint(0, 6))] for _ in range(n)], [r.randint(0, 2) for _ in range(n)],
            [[float(r.randint(0, 6)), float(r.randint(0, 6))] for _ in range(3)], r.randint(1, n)]


def big(r):
    return [[[[round(r.random(), 4) for _ in range(5)] for _ in range(1000)], [r.randint(0, 4) for _ in range(1000)],
             [[round(r.random(), 4) for _ in range(5)] for _ in range(100)], 15]]
