"""Largest rectangle under a skyline."""
from ._topics import STACKS

TITLE, LEVEL, TOPIC, MINUTES = "The biggest poster", 4, STACKS, 28
STATEMENT = """Houses stand side by side, each one metre wide, with the heights given. A poster is a rectangle that hangs flat on the house fronts:
its bottom is on the ground, and no part of it is higher than the house behind it. Return the largest area a poster can have."""
PARAMS, RETURNS = [("heights", "int[]")], "int"
WIDE = ("return",)
LIMITS = ["1 to 200 000 houses with heights from 0 to 1 000 000"]
SAMPLES = [[[2, 1, 5, 6, 2, 3]]]
WHY = "Over the houses of height 5 and 6 it can be 5 high and 2 wide."
IDEA = "For each house ask how far a poster of exactly its height can reach. A stack of rising heights answers it: when a lower house comes, the taller ones on the stack have found their right end, and their left end is the one below them."


def solve(heights):
    stack, best = [], 0
    for i, h in enumerate([*heights, -1]):
        start = i
        while stack and stack[-1][1] >= h:
            start, tall = stack.pop()
            best = max(best, tall * (i - start))
        stack.append((start, h))
    return best


def slow(heights):
    best = 0
    for i in range(len(heights)):
        low = heights[i]
        for j in range(i, len(heights)):
            low = min(low, heights[j])
            best = max(best, low * (j - i + 1))
    return best


def edges():
    return [[[0]], [[7]], [[3, 3, 3]], [[1, 2, 3, 4]], [[4, 3, 2, 1]], [[2, 0, 2]], [[5, 1, 5]]]


def small(r):
    return [[r.randint(0, 8) for _ in range(r.randint(3, 12))]]


def big(r):
    return [[[r.randint(0, 10**6) for _ in range(200_000)]], [list(range(200_000))]]
