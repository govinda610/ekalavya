import numpy as np

from spec.spec import accept, leftover


class Fixed:
    def __init__(self, number):
        self.number = number

    def random(self):
        return self.number


def test_accept():
    p, q = np.array([0.2, 0.8]), np.array([0.8, 0.2])
    assert accept(1, p, q, Fixed(0.999))                        # the large model likes it even more
    assert accept(0, p, q, Fixed(0.24)) and not accept(0, p, q, Fixed(0.26))


def test_leftover():
    assert np.allclose(leftover(np.array([0.5, 0.3, 0.2]), np.array([0.1, 0.7, 0.2])), [1, 0, 0])
    same = np.array([0.4, 0.6])
    assert np.allclose(leftover(same, same), same)
