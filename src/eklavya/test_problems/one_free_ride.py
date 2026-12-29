"""Cheapest route with one half-price ticket."""
from ._topics import GRAPHS

TITLE, LEVEL, TOPIC, MINUTES = "One half-price ticket", 4, GRAPHS, 30
STATEMENT = """Towns are numbered from 0 to `n - 1`. A road is a row `[a, b, cost]` and can be used in both directions. You travel from town 0 to
town `n - 1` and have one voucher: on one road of your choice you pay only half, rounded down. Return the lowest total cost, or -1 if
there is no way."""
PARAMS, RETURNS = [("n", "int"), ("roads", "int[][]")], "int"
WIDE = ("return",)
LIMITS = ["`n` is from 2 to 20 000", "0 to 50 000 roads with costs from 0 to 1 000 000"]
SAMPLES = [[4, [[0, 1, 4], [1, 3, 10], [0, 2, 6], [2, 3, 7]]]]
WHY = "Over town 1 it is 4 + 5 = 9, over town 2 it is 6 + 3 = 9 as well (half of 7, rounded down)."
IDEA = "The voucher makes two worlds: not used yet, and used. Run Dijkstra over pairs (town, used). Adding the voucher to the cheapest normal route afterwards is wrong: another route may gain more from it."


def solve(n, roads):
    import heapq
    near = [[] for _ in range(n)]
    for a, b, c in roads:
        near[a].append((b, c))
        near[b].append((a, c))
    best, heap = {}, [(0, 0, 0)]
    while heap:
        d, town, used = heapq.heappop(heap)
        if (town, used) in best:
            continue
        if town == n - 1:
            return d
        best[town, used] = d
        for b, c in near[town]:
            if (b, used) not in best:
                heapq.heappush(heap, (d + c, b, used))
            if not used and (b, 1) not in best:
                heapq.heappush(heap, (d + c // 2, b, 1))
    return -1


def slow(n, roads):
    big_, best = float("inf"), None
    best = [[big_, big_] for _ in range(n)]
    best[0] = [0, 0]
    for _ in range(n):
        for a, b, c in roads:
            for x, y in ((a, b), (b, a)):
                best[y][0] = min(best[y][0], best[x][0] + c)
                best[y][1] = min(best[y][1], best[x][1] + c, best[x][0] + c // 2)
    return -1 if min(best[-1]) == big_ else min(best[-1])


def edges():
    return [[2, []], [2, [[0, 1, 7]]], [3, [[0, 1, 5]]], [3, [[0, 2, 100], [0, 1, 30], [1, 2, 30]]], [2, [[0, 1, 9], [0, 1, 3]]], [2, [[0, 0, 1], [1, 0, 0]]]]


def small(r):
    return [6, [[r.randrange(6), r.randrange(6), r.randint(0, 20)] for _ in range(9)]]


def big(r):
    n = 20_000
    return [[n, [[i, i + 1, r.randint(1, 1000)] for i in range(n - 1)] + [[r.randrange(n), r.randrange(n), r.randint(10**5, 10**6)] for _ in range(30_000)]]]
