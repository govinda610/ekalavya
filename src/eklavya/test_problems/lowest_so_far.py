"""Best saving against the lowest earlier price."""
from ._topics import ARRAYS

TITLE, LEVEL, TOPIC, MINUTES = "Above the lowest price", 1, ARRAYS, 8
STATEMENT = """You get the price of one item on each day. For every day return how much higher its price is than the lowest price
of all days up to and including it."""
PARAMS, RETURNS = [("prices", "int[]")], "int[]"
LIMITS = ["`prices` has 1 to 100 000 entries, each from -1 000 000 to 1 000 000"]
SAMPLES = [[[5, 3, 8, 2, 2, 7]]]
WHY = "The lowest prices so far are 5, 3, 3, 2, 2, 2."
IDEA = "Carry the lowest price along instead of looking back each day."


def solve(prices):
    out, low = [], prices[0]
    for p in prices:
        low = min(low, p)
        out.append(p - low)
    return out


def slow(prices):
    return [p - min(prices[:i + 1]) for i, p in enumerate(prices)]


def edges():
    return [[[4]], [[-5, -5]], [[9, 8, 7]], [[1, 2, 3]], [[-1, 0, -1000000, 1000000]]]


def small(r):
    return [[r.randint(-20, 20) for _ in range(r.randint(2, 20))]]


def big(r):
    return [[[r.randint(-10**6, 10**6) for _ in range(100_000)]], [list(range(100_000, 0, -1))]]
