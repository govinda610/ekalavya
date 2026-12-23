import random

import pytest

from evalgate.compare import compare
from tests.kit import level, run


def test_the_order_of_questions_does_not_matter():
    old, new = run(level(50, 0.8)), run(level(50, 0.7, offset=3))
    first = compare(old, new)
    random.Random(1).shuffle(new)
    assert compare(old[::-1], new) == first and compare(old, new, seed=9) != first


def test_pairing_makes_small_steady_losses_visible():
    rng = random.Random(2)
    old = {f"q{i}": rng.uniform(0.2, 1) for i in range(80)}
    new = {q: s - 0.05 + rng.uniform(-0.01, 0.01) for q, s in old.items()}
    r = compare(run(old), run(new))
    assert r.verdict == "worse" and r.p_value < 0.01


def test_noise_is_rarely_called_worse():
    rng, worse = random.Random(3), 0
    for _ in range(40):
        old, new = ({f"q{i}": float(rng.random() < 0.8) for i in range(60)} for _ in range(2))
        worse += compare(run(old), run(new), tolerance=0.0, resamples=300).verdict == "worse"
    assert worse <= 5


def test_small_categories_are_left_out_and_an_improvement_is_fine():
    kind = lambda q: "rare" if q < "q003" else "other"
    r = compare(run(level(100, 0.5), kind), run(level(100, 0.9), kind))
    assert r.verdict == "fine" and list(r.categories) == ["other"] and r.difference == pytest.approx(0.4)


def test_flaky_needs_half_a_point():
    r = compare(run({"a": [0.5, 1.0], "b": [0.6, 1.0]}), run({"a": 1.0, "b": 1.0}))
    assert r.flaky == ["a"]
