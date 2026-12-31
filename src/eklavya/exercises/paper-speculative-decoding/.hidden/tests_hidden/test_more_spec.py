import numpy as np

from spec.spec import leftover, step


def test_a_guess_the_large_model_rules_out():
    small, large = (lambda t: np.array([0.0, 1.0])), (lambda t: np.array([1.0, 0.0]))
    assert step([], small, large, 3, np.random.default_rng(0)) == [0]


def test_models_see_the_text_with_the_guesses():
    def after(t):
        out = np.zeros(6); out[(t[-1] + 1) % 6] = 1
        return out
    assert step([2], after, after, 3, np.random.default_rng(0)) == [3, 4, 5, 0]


def test_second_token_follows_the_large_model_too():
    big = {0: np.array([0.7, 0.3]), 1: np.array([0.2, 0.8])}
    small = {0: np.array([0.4, 0.6]), 1: np.array([0.5, 0.5])}
    rng, pairs = np.random.default_rng(3), np.zeros((2, 2))
    for _ in range(20_000):
        tokens = [0]
        while len(tokens) < 3:
            tokens += step(tokens, lambda t: small[t[-1]], lambda t: big[t[-1]], 2, rng)
        pairs[tokens[1], tokens[2]] += 1
    assert np.allclose(pairs / pairs.sum(), big[0][:, None] * np.stack([big[0], big[1]]), atol=0.015)


def test_leftover_adds_up_to_one():
    rng = np.random.default_rng(4)
    p, q = rng.dirichlet(np.ones(8)), rng.dirichlet(np.ones(8))
    rest = leftover(p, q)
    assert np.isclose(rest.sum(), 1) and (rest >= 0).all() and not rest[p <= q].any()


def test_k_of_one():
    rng = np.random.default_rng(5)
    sizes = {len(step([0], lambda t: np.array([0.5, 0.5]), lambda t: np.array([0.9, 0.1]), 1, rng)) for _ in range(200)}
    assert sizes == {1, 2}
