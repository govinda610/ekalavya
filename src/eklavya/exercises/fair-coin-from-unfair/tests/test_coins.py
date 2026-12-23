import random
from fractions import Fraction

import pytest

from chance.coins import below, biased, expected_tosses, fair, streak


def script(text):
    """A coin that shows H and T in this order."""
    tosses = iter(text)
    return lambda: next(tosses) == "H"


def test_fair_takes_the_first_pair_that_differs():
    assert fair(script("HHTTHT")) is True and fair(script("TH")) is False


@pytest.mark.concept("E2 Conditional probability, Bayes' rule, independence, and total probability")
def test_fair_with_a_very_unfair_coin():
    rng = random.Random(0)
    heads = sum(fair(lambda: rng.random() < 0.9) for _ in range(20_000))
    assert abs(heads / 20_000 - 0.5) < 0.015


@pytest.mark.concept("E4 The discrete family: Bernoulli, binomial, geometric, negative binomial, hypergeometric, Poisson")
def test_expected_tosses():
    assert expected_tosses(0.5) == pytest.approx(4) and expected_tosses(0.1) == pytest.approx(11.111, abs=1e-3)


def test_below():
    assert below(5, script("HHHHTHHTT")) == 4, "111 and 101 are too large, 100 is 4"
    assert below(1, script("")) == 0 and below(4, script("HT")) == 2


def test_streak():
    assert streak(Fraction(1, 2), 1) == 2 and streak(Fraction(1, 2), 3) == 14


def test_biased():
    rng = random.Random(1)
    hits = sum(biased(Fraction(1, 3), lambda: rng.random() < 0.5) for _ in range(20_000))
    assert abs(hits / 20_000 - 1 / 3) < 0.015
