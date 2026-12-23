import numpy as np
import pytest

from decoding.sample import probabilities

LOGITS = np.log([0.5, 0.25, 0.15, 0.1])


def test_plain_and_temperature():
    assert np.allclose(probabilities(LOGITS), [0.5, 0.25, 0.15, 0.1])
    hot, cold = probabilities(LOGITS, temperature=2), probabilities(LOGITS, temperature=0.5)
    assert cold[0] > 0.5 > hot[0] and np.allclose(cold[0] / cold[1], 4)
    assert probabilities(LOGITS, temperature=0).tolist() == [1, 0, 0, 0]


@pytest.mark.concept("Decoding: greedy, temperature, top-k and top-p sampling")
def test_top_k():
    assert np.allclose(probabilities(LOGITS, top_k=2), [2 / 3, 1 / 3, 0, 0])
    assert np.allclose(probabilities(np.zeros(4), top_k=2), [0.5, 0.5, 0, 0])
    assert np.allclose(probabilities(LOGITS, top_k=99), [0.5, 0.25, 0.15, 0.1])


@pytest.mark.concept("Decoding: greedy, temperature, top-k and top-p sampling")
def test_top_p_keeps_the_token_that_gets_there():
    assert np.allclose(probabilities(LOGITS, top_p=0.6), [2 / 3, 1 / 3, 0, 0])
    assert np.allclose(probabilities(LOGITS, top_p=0.01), [1, 0, 0, 0])
    assert np.allclose(probabilities(LOGITS[::-1], top_p=0.6), [0, 0, 1 / 3, 2 / 3])


def test_temperature_comes_before_top_p():
    assert np.count_nonzero(probabilities(LOGITS, temperature=0.25, top_p=0.9)) == 1
