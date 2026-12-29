"""Sort version numbers."""
from ._topics import SEARCH

TITLE, LEVEL, TOPIC, MINUTES = "Version order", 2, SEARCH, 12
STATEMENT = """Sort version names from oldest to newest. A version is whole numbers with dots between them, such as `1.12.3`. Compare the
first numbers, then the second, and so on; a missing number counts as 0. Versions that are equal in this sense, such as `1.0` and
`1`, keep the order they came in."""
PARAMS, RETURNS = [("versions", "str[]")], "str[]"
LIMITS = ["1 to 20 000 versions of 1 to 6 numbers, each from 0 to 100 000"]
SAMPLES = [[["1.10", "1.9.3", "1.0", "1", "0.7"]]]
WHY = "As numbers 10 is more than 9. `1.0` and `1` are equal and stay in that order."
IDEA = "Use a sort that keeps equal entries in order (a stable one); then the work is in the key: the numbers as integers, with the zeros at the end removed, so that `1.0` and `1` have the same key."


def solve(versions):
    def key(v):
        numbers = [int(x) for x in v.split(".")]
        while numbers and numbers[-1] == 0:
            numbers.pop()
        return numbers
    return sorted(versions, key=key)


def edges():
    return [[["1"]], [["2.0.0", "2", "2.0"]], [["10", "9", "8.99999"]], [["0", "0.0", "0.0.1"]], [["1.0.1", "1.0", "1.0.0.5"]]]


def small(r):
    return [[".".join(str(r.randint(0, 12)) for _ in range(r.randint(1, 4))) for _ in range(8)]]


def big(r):
    return [[[".".join(str(r.randint(0, 40)) for _ in range(r.randint(1, 6))) for _ in range(20_000)]]]
