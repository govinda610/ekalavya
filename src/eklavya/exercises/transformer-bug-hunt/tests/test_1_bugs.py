import numpy as np
import pytest

from tests.slow import slow_attention, slow_forward
from tinygpt.model import Model, attention, softmax
from tinygpt.params import random_params

TOKENS = [3, 1, 4, 1, 5, 9]


def test_attention_weights_of_a_row_add_up_to_one():
    w = softmax(np.random.default_rng(0).normal(size=(2, 5, 5)))
    assert np.allclose(w.sum(axis=-1), 1), "each token's weights over the others should add up to 1"


@pytest.mark.concept("Attention masking: causal vs bidirectional, cross-attention")
def test_a_token_does_not_see_the_future_but_does_see_itself():
    p, x = random_params()["blocks"][0]["attention"], np.random.default_rng(1).normal(size=(5, 16))
    before = attention(x, p, heads=4)[0]
    changed = x.copy(); changed[3] += 1
    after = attention(changed, p, heads=4)[0]
    assert np.allclose(before[:3], after[:3]), "changing token 3 changed the output for an earlier token"
    assert not np.allclose(before[3], after[3]), "token 3 does not look at itself"


@pytest.mark.concept("Self-attention: queries, keys, values, and scaled dot-product")
def test_attention_matches_the_formula():
    p, x = random_params()["blocks"][0]["attention"], np.random.default_rng(2).normal(size=(6, 16))
    assert np.allclose(attention(x, p, heads=4)[0], slow_attention(x, p, 4))


def test_one_head_matches_the_formula():
    p, x = random_params()["blocks"][0]["attention"], np.random.default_rng(3).normal(size=(4, 16))
    assert np.allclose(attention(x, p, heads=1)[0], slow_attention(x, p, 1))


def test_the_whole_model():
    params = random_params()
    logits = Model(params, heads=4).forward(TOKENS)
    assert logits.shape == (6, 11)
    assert np.allclose(logits, slow_forward(params, 4, TOKENS))
