import numpy as np
import pytest

from conv.conv2d import conv2d, conv2d_loops, max_pool


def test_an_identity_filter_with_padding():
    x = np.random.default_rng(3).normal(size=(2, 1, 6, 6))
    w = np.zeros((1, 1, 3, 3)); w[0, 0, 1, 1] = 1
    assert np.allclose(conv2d(x, w, np.zeros(1), padding=1), x)


def test_channels_are_summed():
    x = np.stack([np.full((3, 3), c) for c in (1.0, 10.0)])[None]
    assert np.allclose(conv2d(x, np.ones((1, 2, 3, 3)), np.array([0.5])), 99.5)


def test_the_filter_covers_the_whole_image():
    assert conv2d(np.ones((1, 1, 3, 4)), np.ones((2, 1, 3, 4)), np.zeros(2)).shape == (1, 2, 1, 1)


def test_the_fast_one_refuses_too_and_changes_nothing():
    x = np.ones((1, 1, 2, 2))
    with pytest.raises(ValueError):
        conv2d(x, np.ones((1, 1, 5, 5)), np.zeros(1))
    conv2d(x, np.ones((1, 1, 2, 2)), np.zeros(1), padding=1)
    assert x.shape == (1, 1, 2, 2) and (x == 1).all()


def test_pooling_negative_numbers_and_uneven_sizes():
    x = -np.ones((1, 2, 5, 5))
    assert max_pool(x, 2).shape == (1, 2, 2, 2) and (max_pool(x, 2) == -1).all()


def test_big_stride_matches():
    rng = np.random.default_rng(4)
    x, w, b = rng.normal(size=(1, 2, 11, 7)), rng.normal(size=(3, 2, 4, 3)), rng.normal(size=3)
    assert np.allclose(conv2d(x, w, b, 4, 1), conv2d_loops(x, w, b, 4, 1))
