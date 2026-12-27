"""When is the last customer done?"""
from ._topics import HEAPS

TITLE, LEVEL, TOPIC, MINUTES = "Open tills", 3, HEAPS, 18
STATEMENT = """Customers stand in one queue. Customer `i` needs `needs[i]` minutes at a till. There are `tills` tills, all free at the start, and
the customer at the front goes to the first one that is free; if several are, to the one with the lowest number. Return, for each
till, the total number of minutes it works."""
PARAMS, RETURNS = [("needs", "int[]"), ("tills", "int")], "int[]"
LIMITS = ["1 to 100 000 customers who need 1 to 10 000 minutes", "`tills` is from 1 to 10 000"]
SAMPLES = [[[5, 2, 3, 4], 2]]
WHY = "Till 0 takes the 5. Till 1 takes the 2 and then, free at minute 2, the 3. At minute 5 both are free, so till 0 takes the 4."
IDEA = "A till is a pair `(time when it is free, number)`. A heap gives the smallest pair, and with it the rule for ties for nothing."


def solve(needs, tills):
    import heapq
    heap = [(0, i) for i in range(tills)]
    work = [0] * tills
    for n in needs:
        t, i = heapq.heappop(heap)
        work[i] += n
        heapq.heappush(heap, (t + n, i))
    return work


def slow(needs, tills):
    work = [0] * tills
    for n in needs:
        work[work.index(min(work))] += n
    return work


def edges():
    return [[[3], 1], [[3], 3], [[1, 1, 1, 1], 2], [[9, 1, 1, 1, 1], 2], [[2, 2, 2], 3]]


def small(r):
    return [[r.randint(1, 9) for _ in range(r.randint(3, 15))], r.randint(1, 4)]


def big(r):
    return [[[r.randint(1, 10_000) for _ in range(100_000)], 10_000]]
