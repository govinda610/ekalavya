"""Macro F1."""
from . import _topics

ML = True
TOPIC = _topics.ML
TITLE, LEVEL, MINUTES = "Macro F1", 1, 14
STATEMENT = """For each class, precision is the share of the examples predicted as that class that really are, recall the share of the real ones that were
found, and F1 is `2 * precision * recall / (precision + recall)`. A share with nothing to divide by is 0, and F1 is 0 when both are 0. Return the
plain average of F1 over all classes that appear in `truth` or in `predicted`."""
PARAMS, RETURNS = [("truth", "int[]"), ("predicted", "int[]")], "float"
LIMITS = ["1 to 200 000 examples, the same number in both", "classes are from 0 to 5000"]
SAMPLES = [[[0, 0, 1, 1], [0, 1, 1, 1]]]
WHY = "Class 0: precision 1, recall 0.5, F1 0.6667. Class 1: precision 0.6667, recall 1, F1 0.8. The average is 0.7333."
IDEA = "F1 is also `2 * hits / (predicted + real)`, which has no division by zero for a class that appears. Count the three numbers per class in one pass."


def solve(truth, predicted):
    from collections import Counter
    real, said, hits = Counter(truth), Counter(predicted), Counter(t for t, p in zip(truth, predicted) if t == p)
    classes = real.keys() | said.keys()
    return sum(2 * hits[c] / (real[c] + said[c]) for c in classes) / len(classes)


def slow(truth, predicted):
    f1 = []
    for c in sorted({*truth, *predicted}):
        hits = sum(t == p == c for t, p in zip(truth, predicted))
        f1.append(2 * hits / (truth.count(c) + predicted.count(c)))
    return sum(f1) / len(f1)


def edges():
    return [[[1], [1]], [[1], [2]], [[0, 0], [0, 0]], [[0, 1, 2], [0, 0, 0]], [[3, 3, 3], [3, 3, 5]]]


def small(r):
    n = r.randint(4, 12)
    return [[r.randint(0, 3) for _ in range(n)] for _ in range(2)]


def big(r):
    return [[[r.randint(0, 5000) for _ in range(200_000)] for _ in range(2)]]
