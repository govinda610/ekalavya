import numpy as np

from lora.lora import forward, gradients, init


def test_gradients_match_small_nudges():
    rng = np.random.default_rng(1)
    W, x, goal = rng.normal(size=(4, 6)), rng.normal(size=(7, 6)), rng.normal(size=(7, 4))
    A, B = rng.normal(size=(2, 6)), rng.normal(size=(4, 2))

    def loss():
        return ((forward(x, W, A, B, 8) - goal) ** 2).sum() / 2

    grads = gradients(x, forward(x, W, A, B, 8) - goal, A, B, 8)
    for M, g in zip((A, B), grads):
        assert g.shape == M.shape
        M[1, 1] += 1e-5; up = loss()
        M[1, 1] -= 2e-5; down = loss()
        M[1, 1] += 1e-5
        assert np.isclose(g[1, 1], (up - down) / 2e-5, rtol=1e-4)


def test_training_learns_a_small_change():
    rng = np.random.default_rng(2)
    W, x = rng.normal(size=(6, 10)), rng.normal(size=(200, 10))
    goal = x @ (W + np.outer(rng.normal(size=6), rng.normal(size=10))).T
    A, B = init(10, 6, 1, rng)
    first = np.mean((forward(x, W, A, B, 1) - goal) ** 2)
    for _ in range(600):
        gA, gB = gradients(x, (forward(x, W, A, B, 1) - goal) / len(x), A, B, 1)
        A, B = A - 0.05 * gA, B - 0.05 * gB
    assert np.mean((forward(x, W, A, B, 1) - goal) ** 2) < first / 1000
