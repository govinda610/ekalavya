import numpy as np
import pytest

from fromscratch.models import macro_f1, split


@pytest.mark.concept("Model evaluation: train/val/test, cross-validation, and data leakage")
def test_every_class_is_in_both_parts():
    y = np.array([0] * 90 + [1] * 10)
    train, test = split(y, 0.2, np.random.default_rng(0))
    assert sorted([*train, *test]) == list(range(100))
    assert (y[test] == 1).sum() == 2 and (y[test] == 0).sum() == 18
    assert set(test) != set(split(y, 0.2, np.random.default_rng(1))[1])


@pytest.mark.concept("Classification metrics: precision, recall, F1, ROC-AUC, PR curves")
def test_macro_f1():
    assert macro_f1(np.array([0, 0, 1, 1]), np.array([0, 1, 1, 1])) == pytest.approx((2 / 3 + 0.8) / 2)
    assert macro_f1(np.array([0] * 9 + [1]), np.zeros(10, dtype=int)) == pytest.approx(0.9474 / 2, abs=1e-3)
