import numpy as np

from lora.lora import forward, merge, trainable_share


def test_merged_weight_gives_the_same_answers():
    rng = np.random.default_rng(3)
    W, A, B, x = rng.normal(size=(5, 7)), rng.normal(size=(3, 7)), rng.normal(size=(5, 3)), rng.normal(size=(2, 7))
    before = W.copy()
    assert np.allclose(x @ merge(W, A, B, 6).T, forward(x, W, A, B, 6))
    assert (W == before).all()


def test_how_little_is_trained():
    assert np.isclose(trainable_share(4096, 4096, 8), 1 / 256)
