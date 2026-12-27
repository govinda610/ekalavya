"""Bug: binary search for the first slot."""
from ._topics import SEARCH

TITLE, LEVEL, TOPIC, MINUTES = "Repair: the first slot", 2, SEARCH, 12
STATEMENT = """`times` is sorted from early to late and may have repeats. The function should return the position of the first time that is `t` or
later, or the length of the list if there is none. It is sometimes wrong and sometimes never ends. Repair it, and keep it quick: the
list can be long."""
PARAMS, RETURNS = [("times", "int[]"), ("t", "int")], "int"
LIMITS = ["0 to 200 000 times from 0 to 1 000 000 000"]
SAMPLES = [[[10, 20, 20, 30], 20], [[10, 20], 25]]
WHY = "The first 20 is at position 1. Nothing is 25 or later, so the second answer is the length."
IDEA = "Say what the two ends mean: everything before `low` is too early, everything from `high` on is late enough. `high` starts at the length, moves to `mid` (which may be the answer), and `low` moves to `mid + 1`."
BROKEN = """
def solution(times: list[int], t: int) -> int:
    low, high = 0, len(times) - 1
    while low < high:
        mid = (low + high) // 2
        if times[mid] <= t:
            low = mid
        else:
            high = mid - 1
    return low
"""


def solve(times, t):
    from bisect import bisect_left
    return bisect_left(times, t)


def edges():
    return [[[], 5], [[5], 5], [[5], 6], [[5], 4], [[5, 5, 5], 5], [[1, 3], 2], [[1, 3, 5, 7], 7], [[1, 3, 5, 7], 8]]


def small(r):
    return [sorted(r.randint(0, 20) for _ in range(r.randint(2, 12))), r.randint(0, 21)]


def big(r):
    return [[sorted(r.randint(0, 10**9) for _ in range(200_000)), 5 * 10**8]]
