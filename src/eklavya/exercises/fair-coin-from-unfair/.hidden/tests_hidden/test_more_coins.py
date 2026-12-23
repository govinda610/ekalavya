import itertools
import random
from collections import Counter
from fractions import Fraction

import pytest

from chance.coins import below, biased, expected_tosses, fair, streak


class OutOfBits(Exception):
    pass


def exact(function, bits):
    """The probability of each result, over all sequences of `bits` fair bits."""
    found = Counter()
    for sequence in itertools.product([False, True], repeat=bits):
        it = iter(sequence)

        def bit():
            for b in it:
                return b
            raise OutOfBits

        try:
            found[function(bit)] += Fraction(1, 2 ** bits)
        except OutOfBits:
            found[None] += Fraction(1, 2 ** bits)
    return found


def test_below_is_exactly_uniform():
    found = exact(lambda bit: below(6, bit), 9)
    assert len({found[i] for i in range(6)}) == 1 and found[None] == Fraction(1, 64)


def test_biased_is_exact():
    p = Fraction(5, 8)
    found = exact(lambda bit: biased(p, bit), 10)
    assert found[True] == p and found[False] == 1 - p
    found = exact(lambda bit: biased(Fraction(1, 3), bit), 12)
    assert abs(found[True] - Fraction(1, 3)) <= Fraction(1, 2 ** 11)


def test_tosses_match_the_formula():
    rng, count = random.Random(3), [0]

    def toss():
        count[0] += 1
        return rng.random() < 0.2

    for _ in range(20_000):
        fair(toss)
    assert count[0] / 20_000 == pytest.approx(expected_tosses(0.2), rel=0.03)


def test_streak_with_a_float_and_none():
    assert streak(0.25, 2) == pytest.approx(20) and streak(Fraction(1, 6), 0) == 0


def test_sure_things():
    assert exact(lambda bit: biased(Fraction(0), bit), 6)[True] == 0
