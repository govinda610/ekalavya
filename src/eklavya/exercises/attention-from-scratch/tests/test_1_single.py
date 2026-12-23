import numpy as np
import pytest

from attn.attention import attend, softmax


def test_softmax():
    assert np.allclose(softmax(np.array([[0.0, np.log(3)]])), [[0.25, 0.75]])
    assert np.allclose(softmax(np.array([1000.0, 1000.0])), 0.5)


@pytest.mark.concept("Self-attention: queries, keys, values, and scaled dot-product")
def test_by_hand():
    q = np.array([[2.0, 0, 0, 0]])
    k = np.array([[1.0, 0, 0, 0], [0, 1, 0, 0]])
    v = np.array([[10.0], [20.0]])
    out, w = attend(q, k, v)
    e = np.exp(1.0)                        # score 2 / sqrt(4) = 1
    assert np.allclose(w, [[e / (e + 1), 1 / (e + 1)]]) and np.allclose(out, [[(10 * e + 20) / (e + 1)]])
