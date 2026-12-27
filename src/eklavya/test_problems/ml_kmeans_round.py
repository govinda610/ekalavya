"""Rounds of k-means."""
from . import _topics

ML = True
TOPIC = _topics.ML
TITLE, LEVEL, MINUTES = "k-means, a few rounds", 3, 25
STATEMENT = """Do `rounds` rounds of k-means without a library. In each round every point goes to its nearest centre (Euclidean distance; of equal ones
the first in the list). Then every centre moves to the average of its points. A centre without points stays where it is. Stop early if no
centre moved. Return the centres."""
PARAMS, RETURNS = [("points", "float[][]"), ("centres", "float[][]"), ("rounds", "int")], "float[][]"
LIMITS = ["1 to 2000 points with 1 to 3 numbers each", "1 to 8 centres", "`rounds` is from 0 to 20"]
SAMPLES = [[[[0.0], [2.0], [10.0]], [[0.0], [9.0]], 1]]
WHY = "0 and 2 go to the first centre, 10 to the second."
IDEA = "Two steps, kept apart: first give out all points with the old centres, then move all centres. Changing a centre while points are still being given out is the usual mistake."


def solve(points, centres, rounds):
    for _ in range(rounds):
        groups = [[] for _ in centres]
        for p in points:
            groups[min(range(len(centres)), key=lambda i: sum((a - b) ** 2 for a, b in zip(p, centres[i])))].append(p)
        moved = [[sum(x) / len(g) for x in zip(*g)] if g else c for g, c in zip(groups, centres)]
        if moved == centres:
            break
        centres = moved
    return centres


def edges():
    return [[[[1.0, 2.0]], [[0.0, 0.0]], 0], [[[1.0, 2.0]], [[0.0, 0.0]], 1], [[[1.0], [1.0]], [[1.0], [50.0]], 3], [[[1.0]], [[0.0], [2.0]], 1],
            [[[0.0], [1.0], [8.0], [9.0]], [[0.0], [1.0]], 10]]


def small(r):
    return [[[float(r.randint(0, 9)), float(r.randint(0, 9))] for _ in range(8)], [[1.0, 1.0], [7.0, 7.5]], r.randint(1, 4)]


def big(r):
    pts = [[round(r.gauss(c, 1), 3), round(r.gauss(-c, 1), 3)] for c in (0, 5, 10, 15) for _ in range(500)]
    return [[pts, [[1.0, 1.0], [2.0, 2.0], [3.0, 3.0], [4.0, 4.0]], 20]]
