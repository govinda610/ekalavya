"""Fewest stamps for a price."""
from ._topics import DP

TITLE, LEVEL, TOPIC, MINUTES = "Stamps for a parcel", 3, DP, 18
STATEMENT = """You have as many stamps as you like of each value in `values`. Return the fewest stamps that add up to exactly `price`, or -1 if it cannot
be done."""
PARAMS, RETURNS = [("values", "int[]"), ("price", "int")], "int"
LIMITS = ["1 to 20 different values from 1 to 10 000", "`price` is from 0 to 50 000"]
SAMPLES = [[[1, 7, 10], 14], [[4, 6], 9]]
WHY = "Two stamps of 7. Taking the largest first would need 10 + 1 + 1 + 1 + 1."
IDEA = "Always taking the largest stamp fails. Work up from 0: the fewest for `p` is one more than the fewest for `p - v`, over all values `v`."


def solve(values, price):
    none = price + 1
    best = [0] + [none] * price
    for v in values:
        for p in range(v, price + 1):
            if best[p - v] + 1 < best[p]:
                best[p] = best[p - v] + 1
    return best[price] if best[price] < none else -1


def slow(values, price):
    if price == 0:
        return 0
    found = [x for v in values if v <= price and (x := slow(values, price - v)) >= 0]
    return 1 + min(found) if found else -1


def edges():
    return [[[5], 0], [[5], 5], [[5], 3], [[2], 7], [[9, 6, 1], 12], [[3, 5], 7], [[10], 5]]


def small(r):
    return [r.sample(range(2, 12), 3), r.randint(0, 22)]


def big(r):
    return [[[3, 7, 11, 19, 23, 101, 463, 997, 1201, 2003], 49_999], [[2 * x for x in range(1, 21)], 49_999]]
