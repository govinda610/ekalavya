import numpy as np

from spec.spec import sample


class Fixed:
    """A generator that gives the numbers it was told to."""

    def __init__(self, *numbers):
        self.numbers = list(numbers)

    def random(self):
        return self.numbers.pop(0)


def test_which_token_comes_out():
    p = np.array([0.2, 0.0, 0.5, 0.3])
    assert [sample(p, Fixed(u)) for u in (0.0, 0.19, 0.21, 0.69, 0.71, 0.999)] == [0, 0, 2, 2, 3, 3]


def test_shares():
    rng, p = np.random.default_rng(0), np.array([0.1, 0.6, 0.3])
    drawn = np.bincount([sample(p, rng) for _ in range(20_000)], minlength=3) / 20_000
    assert np.allclose(drawn, p, atol=0.015)
