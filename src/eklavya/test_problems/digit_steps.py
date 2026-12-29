"""Steps until a number has one digit."""
from ._topics import CORE

TITLE, LEVEL, TOPIC, MINUTES = "Down to one digit", 1, CORE, 8
STATEMENT = """Take a number and multiply its digits that are not 0. Do the same with the result, and go on until one digit is left.
Return how many times you multiplied."""
PARAMS, RETURNS = [("n", "int")], "int"
WIDE = ("n",)
LIMITS = ["`n` is from 0 to 1 000 000 000 000 000"]
SAMPLES = [[3907], [8]]
WHY = "3907 gives 3 x 9 x 7 = 189, then 72, then 14, then 4: four times. 8 already has one digit."
IDEA = "Follow the text: a loop while the number is above 9, a product over its digits, and the zeros left out."


def solve(n):
    steps = 0
    while n > 9:
        product = 1
        for d in str(n):
            product *= int(d) or 1
        n, steps = product, steps + 1
    return steps


def edges():
    return [[0], [9], [10], [100], [99], [10**15], [10**15 - 1]]


def small(r):
    return [r.randint(10, 10**r.randint(2, 12))]


def big(r):
    return [[r.randint(10**14, 10**15)] for _ in range(2)]
