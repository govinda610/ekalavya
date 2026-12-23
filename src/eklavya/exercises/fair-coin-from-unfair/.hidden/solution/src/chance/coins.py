from fractions import Fraction
from typing import Callable


def fair(toss: Callable[[], bool]) -> bool:
    while True:
        first, second = toss(), toss()
        if first != second:
            return first


def expected_tosses(p: float) -> float:
    # a pair differs with probability 2p(1-p), so 1 / (2p(1-p)) pairs are needed
    return 1 / (p * (1 - p))


def below(n: int, bit: Callable[[], bool]) -> int:
    while True:
        value = 0
        for _ in range((n - 1).bit_length()):
            value = 2 * value + bit()
        if value < n:
            return value


def biased(p: Fraction, bit: Callable[[], bool]) -> bool:
    # a random number U with the bits drawn is below p exactly with probability p
    while True:
        p *= 2
        digit = p >= 1
        p -= digit
        drawn = bit()
        if drawn != digit:
            return digit
        if p == 0:
            return False


def streak(p, k: int):
    # E(k) = (E(k-1) + 1) / p: get k-1 in a row, toss once more, start over if it is tails
    expected = 0 * p
    for _ in range(k):
        expected = (expected + 1) / p
    return expected
