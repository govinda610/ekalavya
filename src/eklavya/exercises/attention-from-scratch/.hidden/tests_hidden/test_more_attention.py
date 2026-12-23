import numpy as np

from attn.attention import attend, causal_mask, multi_head


def test_no_look_ahead_in_a_batch():
    rng = np.random.default_rng(4)
    w = {n: rng.normal(size=(8, 8)) for n in ("q", "k", "v", "out")}
    x = rng.normal(size=(3, 6, 8))
    y = x.copy(); y[1, 4] += 3
    a, b = (multi_head(z, w, 4, causal_mask(6, [6, 6, 6])) for z in (x, y))
    assert np.allclose(a[[0, 2]], b[[0, 2]]) and np.allclose(a[1, :4], b[1, :4]) and not np.allclose(a[1, 4:], b[1, 4:])


def test_queries_and_keys_of_different_length():
    rng = np.random.default_rng(5)
    out, w = attend(rng.normal(size=(2, 3, 4)), rng.normal(size=(2, 7, 4)), rng.normal(size=(2, 7, 6)))
    assert out.shape == (2, 3, 6) and w.shape == (2, 3, 7)


def test_an_empty_text_gives_no_nan():
    rng = np.random.default_rng(6)
    w = {n: rng.normal(size=(4, 4)) for n in ("q", "k", "v", "out")}
    assert np.isfinite(multi_head(rng.normal(size=(2, 3, 4)), w, 2, causal_mask(3, [0, 3]))).all()


def test_large_scores():
    out, w = attend(np.full((1, 4), 400.0), np.eye(4) * 400, np.eye(4), np.array([[True, True, False, False]]))
    assert np.allclose(w, [[0.5, 0.5, 0, 0]])
