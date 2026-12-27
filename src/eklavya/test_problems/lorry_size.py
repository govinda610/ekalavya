"""The smallest lorry that is enough."""
from ._topics import SEARCH

TITLE, LEVEL, TOPIC, MINUTES = "How big a lorry?", 3, SEARCH, 20
STATEMENT = """Parcels stand in a line and must be taken away in that order. One lorry makes `trips` trips. On each trip it takes the next
parcels from the front of the line, as long as their weights together are not more than what it can carry. Return the smallest
carrying weight with which all parcels are gone after at most `trips` trips."""
PARAMS, RETURNS = [("weights", "int[]"), ("trips", "int")], "int"
LIMITS = ["1 to 100 000 parcels of weight 1 to 10 000", "`trips` is from 1 to the number of parcels"]
SAMPLES = [[[4, 2, 7, 1, 5], 3]]
WHY = "With 8 the trips are 4 + 2, 7 + 1 and 5. With 7 they would be 4 + 2, 7, 1 + 5, which is three trips as well, so 7 is enough. Less than 7 cannot carry the third parcel."
IDEA = "For a given weight it is easy to count the trips, and more weight never needs more trips. So search by halving between the heaviest parcel and the sum of all."


def solve(weights, trips):
    def needed(limit):
        n, load = 1, 0
        for w in weights:
            if load + w > limit:
                n, load = n + 1, 0
            load += w
        return n
    low, high = max(weights), sum(weights)
    while low < high:
        mid = (low + high) // 2
        if needed(mid) <= trips:
            high = mid
        else:
            low = mid + 1
    return low


def slow(weights, trips):
    limit = max(weights)
    while True:
        n, load = 1, 0
        for w in weights:
            if load + w > limit:
                n, load = n + 1, 0
            load += w
        if n <= trips:
            return limit
        limit += 1


def edges():
    return [[[5], 1], [[1, 2, 3], 1], [[1, 2, 3], 3], [[10, 1, 1, 1], 2], [[1, 1, 1, 10], 2], [[3, 3, 3, 3], 2]]


def small(r):
    w = [r.randint(1, 9) for _ in range(r.randint(3, 12))]
    return [w, r.randint(1, len(w))]


def big(r):
    return [[[r.randint(1, 10_000) for _ in range(100_000)], 5]]
