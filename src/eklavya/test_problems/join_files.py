"""Cheapest order to merge."""
from ._topics import HEAPS

TITLE, LEVEL, TOPIC, MINUTES = "Joining files", 3, HEAPS, 15
STATEMENT = """Joining two files of sizes `a` and `b` takes `a + b` seconds and gives one file of size `a + b`. Return the least total time to
join all files into one. You may choose any two files each time."""
PARAMS, RETURNS = [("sizes", "int[]")], "int"
WIDE = ("return",)
LIMITS = ["1 to 100 000 files of size 1 to 1 000 000"]
SAMPLES = [[[4, 3, 2, 6]]]
WHY = "2 + 3 = 5, then 5 + 4 = 9, then 9 + 6 = 15: together 29."
IDEA = "What is joined early is counted again each time, so always join the two smallest. A heap hands them to you; sorting the list again after every join is too slow."


def solve(sizes):
    import heapq
    heap, total = list(sizes), 0
    heapq.heapify(heap)
    while len(heap) > 1:
        a = heapq.heappop(heap) + heapq.heappop(heap)
        total += a
        heapq.heappush(heap, a)
    return total


def slow(sizes):
    sizes, total = list(sizes), 0
    while len(sizes) > 1:
        a = min(sizes)
        sizes.remove(a)
        b = min(sizes)
        sizes.remove(b)
        sizes.append(a + b)
        total += a + b
    return total


def edges():
    return [[[5]], [[5, 5]], [[1, 1, 1, 1]], [[1, 2, 3, 4, 100]], [[7, 1, 1]]]


def small(r):
    return [[r.randint(1, 20) for _ in range(r.randint(2, 10))]]


def big(r):
    return [[[r.randint(1, 10**6) for _ in range(100_000)]]]
