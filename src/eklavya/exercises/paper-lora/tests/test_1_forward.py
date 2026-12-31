import numpy as np
import pytest

from lora.lora import forward, init


@pytest.mark.concept("C8 The SVD, PCA, and best low-rank approximation (Eckart-Young)")
def test_starts_as_the_old_model():
    rng = np.random.default_rng(0)
    W, x = rng.normal(size=(5, 8)), rng.normal(size=(3, 8))
    A, B = init(8, 5, 2, rng)
    assert A.shape == (2, 8) and B.shape == (5, 2)
    assert A.any() and not B.any()
    assert np.allclose(forward(x, W, A, B, alpha=4), x @ W.T)


def test_by_hand():
    W = np.array([[1.0, 0], [0, 1]])
    A, B = np.array([[1.0, 1]]), np.array([[2.0], [0]])
    assert forward(np.array([[3.0, 4]]), W, A, B, alpha=1).tolist() == [[17, 4]]
    assert forward(np.array([[3.0, 4]]), W, A, B, alpha=0.5).tolist() == [[10, 4]]
