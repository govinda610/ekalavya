import numpy as np
import pytest

from trainer.data import rings
from trainer.loop import accuracy, train
from trainer.model import Net


@pytest.mark.concept("Debugging training: loss not decreasing, overfitting, gradient issues, reproducibility")
def test_it_learns():
    run = train(rings(), epochs=30)
    assert run["loss"][-1] < 0.4 * run["loss"][0], f"the loss went from {run['loss'][0]:.2f} to {run['loss'][-1]:.2f}"
    assert run["accuracy"][-1] > 0.9, f"validation accuracy is {run['accuracy'][-1]:.2f}"


def test_the_same_seed_gives_the_same_run():
    a, b = train(rings(100), epochs=3), train(rings(100), epochs=3)
    assert a["loss"] == b["loss"] and a["accuracy"] == b["accuracy"]


@pytest.mark.concept("Deep learning regularization: dropout, weight decay, early stopping")
def test_measuring_is_steady_and_leaves_training_on():
    net = Net(2, 32, 3, 0.5, np.random.default_rng(0))
    x, y = np.random.default_rng(1).normal(size=(200, 2)), np.zeros(200, dtype=int)
    assert len({accuracy(net, x, y) for _ in range(5)}) == 1, "the same net on the same data gave different accuracies"
    assert net.training is True


def test_every_example_is_used():
    assert train(rings(100), epochs=2, batch=32)["steps"] == 8, "100 examples in batches of 32 are 4 steps per epoch"


def test_validation_is_scaled_like_training():
    data = rings(100)
    mean, spread = data["x"].mean(axis=0), data["x"].std(axis=0)
    assert np.allclose(train(data, epochs=1)["scaled_vx"], (data["vx"] - mean) / spread, atol=1e-4)
