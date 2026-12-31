import numpy as np
import pytest

from spec.spec import step

P, Q = np.array([0.6, 0.3, 0.1]), np.array([0.2, 0.3, 0.5])


def test_a_perfect_guesser_is_always_kept():
    rng = np.random.default_rng(0)
    assert all(len(step([0], lambda t: P, lambda t: P, 4, rng)) == 5 for _ in range(50))


@pytest.mark.concept("Speculative decoding and latency optimization")
def test_the_text_is_as_if_the_large_model_wrote_it():
    rng = np.random.default_rng(1)
    first = [step([0], lambda t: Q, lambda t: P, 3, rng)[0] for _ in range(20_000)]
    assert np.allclose(np.bincount(first, minlength=3) / len(first), P, atol=0.015)


def test_the_text_so_far_is_untouched():
    tokens = [2, 1]
    out = step(tokens, lambda t: Q, lambda t: P, 2, np.random.default_rng(2))
    assert tokens == [2, 1] and 1 <= len(out) <= 3
