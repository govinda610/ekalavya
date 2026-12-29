"""A fee with a free period, blocks and a daily cap."""
from ._topics import CORE

TITLE, LEVEL, TOPIC, MINUTES = "The parking fee", 1, CORE, 8
STATEMENT = """A car park charges like this. The first 15 minutes are free: a stay of 15 minutes or less costs nothing. A
longer stay pays for all its minutes in blocks of 30, and a block that has begun counts in full. Every block costs `rate`. No
24-hour period costs more than `cap`: the periods are counted from the moment the car arrives, and the last one may be shorter.
Return the fee for a stay of `minutes`."""
PARAMS, RETURNS = [("minutes", "int"), ("rate", "int"), ("cap", "int")], "int"
WIDE = ("return",)
LIMITS = ["`minutes` is from 0 to 1 000 000 000", "`rate` and `cap` are from 1 to 10 000"]
SAMPLES = [[40, 20, 300], [1500, 20, 300]]
WHY = "40 minutes are two blocks, 40. In the second sample the first 24 hours (1440 minutes) reach the cap of 300, and the last 60 minutes add two blocks: 340."
IDEA = "Split the stay with `divmod(minutes, 1440)`. Whole days cost `min(cap, 48 * rate)`; the rest costs its blocks, rounded up, and at most the cap."


def solve(minutes, rate, cap):
    if minutes <= 15:
        return 0
    days, rest = divmod(minutes, 1440)
    return days * min(cap, 48 * rate) + min(cap, (rest + 29) // 30 * rate)


def edges():
    return [[0, 5, 100], [15, 5, 100], [16, 5, 100], [30, 5, 100], [31, 5, 100], [1440, 5, 100], [1441, 5, 100],
            [1440, 1, 10_000], [2890, 7, 50]]


def small(r):
    return [r.randint(1, 6000), r.randint(1, 50), r.randint(50, 900)]


def big(r):
    return [[10**9, 9999, 10_000], [999_999_999, 100, 3000]]
