import tracemalloc

import numpy as np

from lora.lora import forward, gradients, init, merge, trainable_share


def test_the_full_change_is_never_built():
    d, rng = 3000, np.random.default_rng(0)
    W = np.zeros((d, d), dtype=np.float32)
    A, B = init(d, d, 2, rng)
    x = np.ones((1, d))
    x @ W.T.astype(np.float32, copy=False)
    tracemalloc.start()
    x32 = x.astype(np.float32)
    forward(x32, W, A.astype(np.float32), B.astype(np.float32), 2)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak < d * d * 4 / 4, "forward built the whole (d_out, d_in) change"


def test_init_is_small_and_uses_the_generator():
    A, _ = init(400, 3, 16, np.random.default_rng(5))
    assert 0.008 < A.std() < 0.012
    assert (A == init(400, 3, 16, np.random.default_rng(5))[0]).all()


def test_scale_uses_the_rank():
    rng = np.random.default_rng(6)
    W, x, A, B = np.zeros((3, 4)), rng.normal(size=(2, 4)), rng.normal(size=(2, 4)), rng.normal(size=(3, 2))
    assert np.allclose(forward(x, W, A, B, 8), x @ (B @ A).T * 4)
    gA, gB = gradients(x, np.ones((2, 3)), A, B, 8)
    hA, hB = gradients(x, np.ones((2, 3)), A, B, 4)
    assert np.allclose(gA, 2 * hA) and np.allclose(gB, 2 * hB)


def test_two_tasks_share_one_base():
    rng = np.random.default_rng(7)
    W = rng.normal(size=(3, 3)); base = W.copy()
    one = merge(W, rng.normal(size=(1, 3)), rng.normal(size=(3, 1)), 1)
    two = merge(W, np.zeros((1, 3)), np.zeros((3, 1)), 1)
    assert not np.allclose(one, base) and np.allclose(two, base) and (W == base).all()


def test_share_of_a_layer_that_is_not_square():
    assert np.isclose(trainable_share(10, 40, 2), 100 / 400)
