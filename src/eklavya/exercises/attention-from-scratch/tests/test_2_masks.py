import numpy as np
import pytest

from attn.attention import attend, causal_mask


@pytest.mark.concept("Attention masking: causal vs bidirectional, cross-attention")
def test_causal():
    assert causal_mask(3).tolist() == [[True, False, False], [True, True, False], [True, True, True]]


@pytest.mark.concept("Attention masking: causal vs bidirectional, cross-attention")
def test_padding():
    mask = causal_mask(3, lengths=[2, 3])
    assert mask.shape == (2, 1, 3, 3)
    assert mask[0, 0].tolist() == [[True, False, False], [True, True, False], [True, True, False]]


def test_what_is_masked_gets_no_weight():
    rng = np.random.default_rng(0)
    q, k, v = (rng.normal(size=(2, 3, 4)) for _ in range(3))
    out, w = attend(q, k, v, causal_mask(3))
    assert np.allclose(w[:, 0], [[1, 0, 0]] * 2) and np.allclose(w.sum(-1), 1) and np.allclose(out[:, 0], v[:, 0])


def test_a_row_that_sees_nothing():
    q = np.ones((1, 2)); k = v = np.ones((3, 2))
    out, w = attend(q, k, v, np.zeros((1, 3), dtype=bool))
    assert np.all(w == 0) and np.all(out == 0)
