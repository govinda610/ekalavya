import time

import numpy as np
import pytest

from conv.conv2d import conv2d, conv2d_loops, max_pool


def test_same_result():
    rng = np.random.default_rng(0)
    x, w, b = rng.normal(size=(2, 3, 9, 8)), rng.normal(size=(5, 3, 3, 2)), rng.normal(size=5)
    for stride in (1, 2, 3):
        for padding in (0, 1, 2):
            assert np.allclose(conv2d(x, w, b, stride, padding), conv2d_loops(x, w, b, stride, padding))


@pytest.mark.concept("Data science staples: NumPy (arrays, vectorized ops, broadcasting)")
def test_much_faster():
    rng = np.random.default_rng(1)
    x, w, b = rng.normal(size=(1, 3, 48, 48)), rng.normal(size=(8, 3, 3, 3)), np.zeros(8)

    def seconds(f):
        start = time.perf_counter(); f(x, w, b); return time.perf_counter() - start

    slow, fast = seconds(conv2d_loops), min(seconds(conv2d) for _ in range(3))
    assert slow / fast > 20, f"only {slow / fast:.1f} times faster"


def test_max_pool():
    x = np.arange(16.0).reshape(1, 1, 4, 4)
    assert max_pool(x, 2).tolist() == [[[[5, 7], [13, 15]]]] and max_pool(x, 2, stride=1).shape == (1, 1, 3, 3)
