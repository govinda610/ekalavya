"""An order that respects what must come first."""
from ._topics import GRAPHS

TITLE, LEVEL, TOPIC, MINUTES = "The order of work", 4, GRAPHS, 25
STATEMENT = """There are `n` jobs, numbered from 0. A rule `[a, b]` says that job `a` must be done before job `b`. Return an order of all jobs that
follows every rule. Where several jobs could be next, take the one with the lowest number. If no order is possible, return an empty
list."""
PARAMS, RETURNS = [("n", "int"), ("rules", "int[][]")], "int[]"
LIMITS = ["`n` is from 1 to 50 000", "0 to 100 000 rules; the same rule may appear twice"]
SAMPLES = [[4, [[2, 0], [3, 1], [0, 1]]], [2, [[0, 1], [1, 0]]]]
WHY = "At first 2 and 3 are possible; 2 is lower. Then 0 becomes possible and is lower than 3."
IDEA = "Count for each job how many rules still hold it back. Jobs with none go on a heap, which gives the lowest number; doing a job lowers the counts of those after it. Fewer than `n` jobs at the end means there is a circle."


def solve(n, rules):
    import heapq
    after, waits = [[] for _ in range(n)], [0] * n
    for a, b in rules:
        after[a].append(b)
        waits[b] += 1
    ready, out = [i for i in range(n) if not waits[i]], []
    while ready:
        a = heapq.heappop(ready)
        out.append(a)
        for b in after[a]:
            waits[b] -= 1
            if not waits[b]:
                heapq.heappush(ready, b)
    return out if len(out) == n else []


def slow(n, rules):
    out, done = [], set()
    while len(out) < n:
        held = {b for a, b in rules if a not in done}
        ready = [i for i in range(n) if i not in done and i not in held]
        if not ready:
            return []
        out.append(ready[0])
        done.add(ready[0])
    return out


def edges():
    return [[1, []], [3, []], [1, [[0, 0]]], [3, [[2, 1], [1, 0]]], [3, [[0, 1], [0, 1]]], [5, [[4, 0], [3, 0], [0, 1]]]]


def small(r):
    order = r.sample(range(7), 7)
    return [7, [sorted(r.sample(range(7), 2), key=order.index) for _ in range(7)]]


def big(r):
    n = 50_000
    order = r.sample(range(n), n)
    return [[n, [[order[a := r.randrange(n - 1)], order[r.randrange(a + 1, n)]] for _ in range(100_000)]]]
