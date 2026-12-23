import numpy as np
import pytest

from fromscratch.models import fit_logistic, kmeans, macro_f1, nearest, split


def test_split_sizes_for_odd_classes():
    y = np.array(["a"] * 7 + ["b"] * 3 + ["c"])
    train, test = split(y, 0.3, np.random.default_rng(3))
    assert [int((y[test] == c).sum()) for c in "abc"] == [2, 1, 0] and len(train) + len(test) == 11


def test_the_labels_fit_the_returned_centres():
    x = np.random.default_rng(1).normal(size=(80, 3))
    centres, labels, _ = kmeans(x, 5, np.random.default_rng(2))
    assert np.array_equal(labels, nearest(x, centres))


def test_kmeans_with_one_cluster_and_with_as_many_as_rows():
    x = np.random.default_rng(1).normal(size=(6, 2))
    assert np.allclose(kmeans(x, 1, np.random.default_rng(0))[0][0], x.mean(axis=0))
    assert kmeans(x, 6, np.random.default_rng(0))[2] == pytest.approx(0)


def test_logistic_gradient_is_the_mean_not_the_sum():
    x, y = np.random.default_rng(5).normal(size=(50, 2)), np.random.default_rng(6).integers(0, 2, 50).astype(float)
    a, b = fit_logistic(x, y, steps=20), fit_logistic(np.tile(x, (4, 1)), np.tile(y, 4), steps=20)
    assert np.allclose(a[0], b[0])


def test_macro_f1_three_classes():
    y, g = np.array([0, 1, 2, 2]), np.array([0, 2, 2, 1])
    assert macro_f1(y, g) == pytest.approx((1 + 0 + 0.5) / 3)


def test_the_table_is_left_alone():
    x = np.arange(12.0).reshape(6, 2)
    kmeans(x, 2, np.random.default_rng(0))
    assert x.tolist() == np.arange(12.0).reshape(6, 2).tolist()
