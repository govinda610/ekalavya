"""Bookings with the most money."""
from ._topics import DP

TITLE, LEVEL, TOPIC, MINUTES = "The best bookings", 4, DP, 30
STATEMENT = """You rent out one hall. Each request is a row `[start, end, price]`. Requests you accept must not overlap; one may begin at the moment
another ends. Return the most money you can make."""
PARAMS, RETURNS = [("requests", "int[][]")], "int"
LIMITS = ["1 to 50 000 requests, with 0 ≤ start < end ≤ 1 000 000 000 and prices from 1 to 10 000"]
SAMPLES = [[[[1, 4, 50], [3, 6, 80], [4, 8, 40], [6, 9, 30]]]]
WHY = "The second and the fourth do not overlap and bring 110."
IDEA = "Sort by end. The best up to a request is either without it, or its price plus the best of everything that ends by its start; a binary search finds that place."


def solve(requests):
    from bisect import bisect_right
    ends, best = [0], [0]
    for start, end, price in sorted(requests, key=lambda x: x[1]):
        value = best[bisect_right(ends, start) - 1] + price
        ends.append(end)
        best.append(max(best[-1], value))
    return best[-1]


def slow(requests):
    rows, best = sorted(requests, key=lambda x: x[1]), []
    for i, (start, _, price) in enumerate(rows):
        best.append(price + max((best[j] for j in range(i) if rows[j][1] <= start), default=0))
    return max(best)


def edges():
    return [[[[0, 1, 5]]], [[[0, 5, 1], [0, 5, 9]]], [[[0, 5, 5], [5, 9, 5]]], [[[0, 10, 10], [1, 2, 4], [3, 4, 4], [5, 6, 4]]],
            [[[5, 9, 3], [0, 6, 4]]]]


def small(r):
    return [[[s := r.randint(0, 20), s + r.randint(1, 8), r.randint(1, 30)] for _ in range(8)]]


def big(r):
    return [[[[s := r.randint(0, 10**9 - 10**6), s + r.randint(1, 10**6), r.randint(1, 10_000)] for _ in range(50_000)]]]
