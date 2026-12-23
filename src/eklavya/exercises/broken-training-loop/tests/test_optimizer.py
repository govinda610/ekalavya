import numpy as np
import pytest

from trainer.optim import AdamW


def by_hand(p, grads, rate, decay, b1=0.9, b2=0.999, eps=1e-8):
    m = v = 0.0
    for t, g in enumerate(grads, 1):
        m, v = b1 * m + (1 - b1) * g, b2 * v + (1 - b2) * g * g
        p = p - rate * (m / (1 - b1 ** t)) / ((v / (1 - b2 ** t)) ** 0.5 + eps) - rate * decay * p
    return p


@pytest.mark.concept("Optimizers for deep learning: momentum, RMSProp, Adam, AdamW")
@pytest.mark.parametrize("decay", [0.0, 0.1])
def test_updates_match_the_formula(decay):
    params = {"a": np.array([1.0]), "b": np.array([-2.0])}
    optim = AdamW(params, rate=0.1, decay=decay)
    for g in (0.5, -1.0, 0.25):
        optim.step({"a": np.array([g]), "b": np.array([3 * g])})
    assert params["a"][0] == pytest.approx(by_hand(1.0, [0.5, -1.0, 0.25], 0.1, decay))
    assert params["b"][0] == pytest.approx(by_hand(-2.0, [1.5, -3.0, 0.75], 0.1, decay))
