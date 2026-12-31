import numpy as np

from dpo.dpo import answer_logprob, dpo_gradient, dpo_loss, log_softmax


def test_log_softmax_very_uneven():
    out = log_softmax(np.array([0.0, -2000.0]))
    assert np.isclose(out[0], 0) and np.isclose(out[1], -2000)


def test_padding_never_counts():
    rng = np.random.default_rng(1)
    logits, tokens = rng.normal(size=(2, 6, 5)), rng.integers(0, 5, (2, 6))
    answer = np.array([[0, 0, 1, 1, 0, 0], [0, 1, 1, 1, 1, 0]], dtype=bool)
    before = answer_logprob(logits, tokens, answer)
    changed = tokens.copy(); changed[0, 4:] = 0; changed[1, 5] = 0
    logits2 = logits.copy(); logits2[0, 3:] = 9; logits2[1, 4:] = -9
    assert before.shape == (2,) and np.allclose(before, answer_logprob(logits2, changed, answer))


def test_the_reference_matters():
    a, b = np.array([-1.0]), np.array([-2.0])
    assert dpo_loss(a, b, a - 1, b, 1) < dpo_loss(a, b, a, b, 1) < dpo_loss(a, b, a + 1, b, 1)


def test_beta_scales_the_push_and_the_mean_is_over_pairs():
    z = np.zeros(4)
    up, down = dpo_gradient(z, z, z, z, beta=0.2)
    assert np.allclose(up, -0.2 / 2 / 4) and np.allclose(down, 0.2 / 2 / 4)


def test_gradient_with_huge_margins():
    z = np.zeros(1)
    with np.errstate(all="raise", under="ignore"):
        up, _ = dpo_gradient(z - 5000, z, z, z, beta=1)
        far, _ = dpo_gradient(z + 5000, z, z, z, beta=1)
    assert np.isclose(up[0], -1) and far[0] == 0


def test_following_the_gradient_learns_the_preference():
    chosen, rejected, ref = np.array([-6.0]), np.array([-2.0]), (np.array([-6.0]), np.array([-2.0]))
    for _ in range(200):
        up, down = dpo_gradient(chosen, rejected, *ref, beta=0.5)
        chosen, rejected = chosen - up, rejected - down
    assert dpo_loss(chosen, rejected, *ref, 0.5) < 0.05
