import numpy as np
import pytest

from attn.attention import attend, causal_mask, multi_head


def weights(D, seed=0):
    rng = np.random.default_rng(seed)
    return {name: rng.normal(size=(D, D)) for name in ("q", "k", "v", "out")}


@pytest.mark.concept("Multi-head attention and the full Transformer block")
def test_same_as_one_head_at_a_time():
    x, w = np.random.default_rng(1).normal(size=(2, 5, 12)), weights(12)
    parts = [attend(*((x @ w[n])[..., h * 4:h * 4 + 4] for n in "qkv"), causal_mask(5))[0] for h in range(3)]
    assert np.allclose(multi_head(x, w, 3, causal_mask(5)), np.concatenate(parts, axis=-1) @ w["out"])


def test_padding_does_not_change_the_real_tokens():
    w, rng = weights(8), np.random.default_rng(2)
    x = rng.normal(size=(1, 5, 8))
    alone = multi_head(x[:, :3], w, 2, causal_mask(3))
    padded = multi_head(x, w, 2, causal_mask(5, lengths=[3]))
    assert np.allclose(alone, padded[:, :3])


def test_heads_must_fit():
    with pytest.raises(ValueError):
        multi_head(np.zeros((1, 2, 10)), weights(10), 3)
