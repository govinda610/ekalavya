import numpy as np
import pytest

from conv.conv2d import conv2d_loops


def test_by_hand():
    x = np.arange(9.0).reshape(1, 1, 3, 3)
    w = np.array([[[[1.0, 0], [0, 2]]]])
    assert conv2d_loops(x, w, np.array([10.0])).tolist() == [[[[18, 21], [27, 30]]]]


@pytest.mark.concept("Convolutional neural networks: filters, pooling, architectures")
def test_sizes():
    w, b = np.ones((4, 3, 3, 3)), np.zeros(4)
    x = np.ones((2, 3, 7, 5))
    assert conv2d_loops(x, w, b).shape == (2, 4, 5, 3)
    assert conv2d_loops(x, w, b, stride=2).shape == (2, 4, 3, 2)
    assert conv2d_loops(x, w, b, stride=2, padding=1).shape == (2, 4, 4, 3)
    assert conv2d_loops(x, w, b, padding=1)[0, 0, 0, 0] == 12


def test_what_does_not_fit():
    with pytest.raises(ValueError):
        conv2d_loops(np.ones((1, 1, 2, 2)), np.ones((1, 1, 3, 3)), np.zeros(1))
    with pytest.raises(ValueError):
        conv2d_loops(np.ones((1, 2, 5, 5)), np.ones((1, 1, 3, 3)), np.zeros(1))
