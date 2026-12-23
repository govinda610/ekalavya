import numpy as np
import pytest

import trainer.loop as loop
from trainer.data import rings
from trainer.loop import train


def test_labels_stay_with_their_examples(monkeypatch):
    data = rings(96)
    lookup = {tuple(np.round((row - data["x"].mean(0)) / (data["x"].std(0) + 1e-8), 6)): label for row, label in zip(data["x"], data["y"])}
    real = loop.Net.backward
    seen = []

    def watched(self, logits, labels):
        for row, label in zip(self._seen[0], labels):
            assert lookup[tuple(np.round(row, 6))] == label, "an example was trained with another example's label"
            seen.append(tuple(np.round(row, 6)))
        return real(self, logits, labels)

    monkeypatch.setattr(loop.Net, "backward", watched)
    train(data, epochs=2, batch=32)
    assert sorted(seen[:96]) == sorted(lookup) and seen[:96] != seen[96:], "each epoch should use every example, in a new order"


def test_gradients_do_not_pile_up(monkeypatch):
    clears, real = [], loop.Net.clear_grads
    monkeypatch.setattr(loop.Net, "clear_grads", lambda self: (clears.append(1), real(self)))
    steps = train(rings(64), epochs=2, batch=32)["steps"]
    assert len(clears) >= steps


@pytest.mark.parametrize("seed", [1, 2])
def test_other_seeds_learn_too(seed):
    assert train(rings(seed=seed), epochs=30, seed=seed)["accuracy"][-1] > 0.9


def test_the_data_is_left_alone():
    data = rings(64)
    before = {k: v.copy() for k, v in data.items()}
    train(data, epochs=1)
    assert all((data[k] == before[k]).all() for k in data)
