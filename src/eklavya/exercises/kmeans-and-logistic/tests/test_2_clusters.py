import numpy as np
import pytest

from fromscratch.models import kmeans, nearest


def blobs(seed=0):
    rng = np.random.default_rng(seed)
    centres = np.array([[0, 0], [8, 0], [0, 8]])
    return np.concatenate([rng.normal(c, 0.5, (40, 2)) for c in centres]), np.repeat([0, 1, 2], 40)


def test_nearest():
    assert nearest(np.array([[0.0], [4], [5], [9]]), np.array([[0.0], [10]])).tolist() == [0, 0, 0, 1]


@pytest.mark.concept("Clustering: k-means, hierarchical, DBSCAN")
def test_finds_the_groups():
    x, truth = blobs()
    centres, labels, inertia = min((kmeans(x, 3, np.random.default_rng(s)) for s in range(5)), key=lambda r: r[2])
    assert all(len(set(labels[truth == c])) == 1 for c in range(3)) and len(set(labels)) == 3
    assert inertia == pytest.approx(((x - centres[labels]) ** 2).sum())
    assert np.allclose(centres[labels[0]], x[:40].mean(axis=0))


def test_no_empty_cluster():
    x = np.array([[0.0], [0], [0], [0], [5], [9]])
    for seed in range(20):
        assert len(set(kmeans(x, 3, np.random.default_rng(seed))[1])) == 3
