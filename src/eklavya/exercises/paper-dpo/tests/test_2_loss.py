import numpy as np

from dpo.dpo import dpo_loss

Z = np.zeros(1)


def test_an_untrained_model_scores_log_two():
    a, b = np.array([-3.0, -9]), np.array([-5.0, -2])
    assert np.isclose(dpo_loss(a, b, a, b, beta=0.1), np.log(2))


def test_by_hand():
    loss = dpo_loss(np.array([-1.0]), np.array([-4.0]), np.array([-2.0]), np.array([-3.0]), beta=0.5)
    assert np.isclose(loss, np.log(1 + np.exp(-1)))


def test_huge_margins_stay_finite():
    assert np.isclose(dpo_loss(Z - 5000, Z, Z, Z, beta=1), 5000)
    assert np.isclose(dpo_loss(Z + 5000, Z, Z, Z, beta=1), 0)
