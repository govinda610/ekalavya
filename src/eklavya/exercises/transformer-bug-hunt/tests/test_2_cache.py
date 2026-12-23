import numpy as np
import pytest

import tinygpt.model as model
from tinygpt.params import random_params

TOKENS = [3, 1, 4, 1, 5, 9, 2]


@pytest.mark.concept("KV cache, prompt caching, and continuous batching")
def test_step_by_step_gives_the_same_logits():
    m = model.Model(random_params(), heads=4)
    full, cache = m.forward(TOKENS), None
    for t, token in enumerate(TOKENS):
        logits, cache = m.step(token, cache)
        assert np.allclose(logits, full[t]), f"different logits at position {t}"


@pytest.mark.concept("KV cache, prompt caching, and continuous batching")
def test_only_the_new_token_is_computed(monkeypatch):
    m, sizes, real = model.Model(random_params(), heads=4), [], model.attention

    def watched(x, *args, **kwargs):
        sizes.append(len(x))
        return real(x, *args, **kwargs)

    monkeypatch.setattr(model, "attention", watched)
    cache = None
    for token in TOKENS:
        _, cache = m.step(token, cache)
    assert sizes == [1] * (2 * len(TOKENS)), "earlier tokens were computed again"
