import numpy as np

from dpo.dpo import dpo_gradient, dpo_loss


def test_gradient_matches_small_nudges():
    rng = np.random.default_rng(0)
    parts = [rng.normal(size=4) for _ in range(4)]
    up, down = dpo_gradient(*parts, beta=0.7)
    for which, grad in ((0, up), (1, down)):
        for i in range(4):
            hi = [p.copy() for p in parts]; hi[which][i] += 1e-5
            lo = [p.copy() for p in parts]; lo[which][i] -= 1e-5
            assert np.isclose(grad[i], (dpo_loss(*hi, 0.7) - dpo_loss(*lo, 0.7)) / 2e-5, atol=1e-7)


def test_a_learned_pair_is_left_alone():
    z = np.zeros(2)
    up, down = dpo_gradient(np.array([0.0, 50]), z, z, z, beta=1)
    assert np.isclose(up[0], -0.25) and np.isclose(down[0], 0.25)
    assert abs(up[1]) < 1e-9 and abs(down[1]) < 1e-9
