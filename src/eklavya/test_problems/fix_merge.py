"""Bug: merging two sorted lists."""
from ._topics import ARRAYS

TITLE, LEVEL, TOPIC, MINUTES = "Repair: one list from two", 1, ARRAYS, 10
STATEMENT = """`a` and `b` are sorted from low to high. The function should return one sorted list with the values of both, each value only once. Some
values are lost and some appear twice. Repair it."""
PARAMS, RETURNS = [("a", "int[]"), ("b", "int[]")], "int[]"
LIMITS = ["0 to 100 000 values each, from -1 000 000 to 1 000 000; a list may have repeats"]
SAMPLES = [[[1, 3, 3, 5], [2, 3, 8, 9]]]
WHY = "3 is in both lists and twice in the first, but appears once."
IDEA = "The loop ends when one list is used up, and the rest of the other still has to follow. And check against the last value put out, whichever list it came from."
BROKEN = """
def solution(a: list[int], b: list[int]) -> list[int]:
    out, i, j = [], 0, 0
    while i < len(a) and j < len(b):
        if a[i] < b[j]:
            out.append(a[i])
            i += 1
        elif a[i] > b[j]:
            out.append(b[j])
            j += 1
        else:
            i += 1
            j += 1
    return out
"""


def solve(a, b):
    return sorted({*a, *b})


def edges():
    return [[[], []], [[1], []], [[], [1, 1]], [[1, 2], [3, 4]], [[3, 4], [1, 2]], [[2, 2], [2, 2]]]


def small(r):
    return [sorted(r.randint(-5, 9) for _ in range(r.randint(0, 7))) for _ in range(2)]


def big(r):
    return [[sorted(r.randint(-10**6, 10**6) for _ in range(100_000)) for _ in range(2)]]
