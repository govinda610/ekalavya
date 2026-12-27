"""Clean a column."""
from . import _topics

ML = True
TOPIC = _topics.ML
TITLE, LEVEL, MINUTES = "Fill the gaps, then scale", 1, 14
STATEMENT = """A column of numbers arrives as text; `?` marks a missing value. Replace every missing value by the median of the values that are there (for an
even number of values, the average of the middle two). Then scale the column: subtract its mean and divide by its standard deviation, with the
number of all rows as the divisor (not one less). If the standard deviation is 0, return zeros."""
PARAMS, RETURNS = [("column", "str[]")], "float[]"
LIMITS = ["1 to 50 000 entries: numbers with at most 3 decimals, or `?`; at least one is a number"]
SAMPLES = [[["1", "?", "3", "8"]]]
WHY = "The median of 1, 3, 8 is 3, so the column is 1, 3, 3, 8 with mean 3.75."
IDEA = "The order matters: median from the known values only, fill, and then mean and deviation over the filled column."


def solve(column):
    known = sorted(float(v) for v in column if v != "?")
    n = len(known)
    median = (known[(n - 1) // 2] + known[n // 2]) / 2
    values = [median if v == "?" else float(v) for v in column]
    mean = sum(values) / len(values)
    sd = (sum((v - mean) ** 2 for v in values) / len(values)) ** .5
    return [0.0 if sd < 1e-12 else (v - mean) / sd for v in values]


def edges():
    return [[["5"]], [["5", "?"]], [["1", "2"]], [["1", "2", "?"]], [["-1.5", "0", "1.5"]], [["7", "7", "7"]]]


def small(r):
    return [["4"] + [r.choice(["?", str(r.randint(-9, 9)), str(round(r.uniform(-5, 5), 2))]) for _ in range(7)]]


def big(r):
    return [[["1"] + [r.choice(["?", str(r.randint(-999, 999))]) for _ in range(49_999)]]]
