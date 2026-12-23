import numpy as np

from decoding.sample import generate, greedy, probabilities
from fakes.models import FixedRandom, TableModel


def test_always_a_distribution():
    rng = np.random.default_rng(0)
    for _ in range(200):
        logits = rng.normal(0, 5, 12)
        p = probabilities(logits, rng.uniform(0.1, 3), int(rng.integers(1, 15)), rng.uniform(0.01, 1))
        assert np.isclose(p.sum(), 1) and (p >= 0).all() and p[np.argmax(logits)] == p.max() > 0


def test_top_p_works_on_what_top_k_left():
    logits = np.log([0.4, 0.3, 0.2, 0.1])
    assert np.allclose(probabilities(logits, top_k=2, top_p=0.55), [1, 0, 0, 0])


def test_large_logits():
    assert np.allclose(probabilities(np.array([1000.0, 1000.0, 0.0])), [0.5, 0.5, 0])


def test_top_k_one_is_greedy():
    rng = np.random.default_rng(1)
    m = TableModel(rng.normal(size=(6, 6)))
    assert generate(m, [0], 8, rng, top_k=1) == greedy(m, [0], 8)


def test_frequencies():
    m = TableModel([np.log([0.7, 0.2, 0.1])] * 3)
    rng = np.random.default_rng(2)
    first = [generate(m, [0], 1, rng)[0] for _ in range(4000)]
    assert abs(first.count(0) / 4000 - 0.7) < 0.03


def test_the_inputs_are_left_alone():
    logits = np.array([1.0, 2.0, 3.0])
    probabilities(logits, 0.5, 1, 0.5)
    assert logits.tolist() == [1, 2, 3]


def test_the_highest_draw_is_still_a_token():
    m = TableModel([[0.1] * 7] * 7)
    assert generate(m, [0], 1, FixedRandom(np.nextafter(1, 0))) == [6]
