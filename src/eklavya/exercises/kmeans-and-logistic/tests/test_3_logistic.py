import warnings

import numpy as np
import pytest

from fromscratch.models import fit_logistic, sigmoid


@pytest.mark.concept("Logistic regression and generalized linear models")
def test_learns_a_line():
    x = np.random.default_rng(0).normal(size=(300, 2))
    y = (x @ [2.0, -1.0] + 0.5 > 0).astype(float)
    w, b = fit_logistic(x, y)
    assert np.mean((x @ w + b > 0) == y) > 0.97 and w[0] > 0 > w[1] and b > 0


def test_one_step_by_hand():
    w, b = fit_logistic(np.array([[1.0], [3.0]]), np.array([1.0, 0.0]), rate=1.0, steps=1)
    assert w[0] == pytest.approx(-0.5) and b == pytest.approx(0.0)


def test_the_penalty_shrinks_the_weights_but_not_the_bias():
    x, y = np.array([[-1.0], [1.0], [1.0], [1.0]]), np.array([0.0, 1, 1, 1])
    free, held = fit_logistic(x, y, steps=2000), fit_logistic(x, y, steps=2000, l2=1.0)
    assert abs(held[0][0]) < 0.3 * abs(free[0][0]) and held[1] > 0.5


def test_large_scores():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert sigmoid(np.array([-1000.0, 0, 1000])).tolist() == pytest.approx([0, 0.5, 1])
