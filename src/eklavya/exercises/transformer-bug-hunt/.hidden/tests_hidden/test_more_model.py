import numpy as np
import pytest

from tests.slow import slow_forward
from tinygpt.model import Model, softmax
from tinygpt.params import random_params


@pytest.mark.parametrize("heads, blocks, seed", [(1, 1, 1), (2, 3, 2), (8, 2, 3), (16, 1, 4)])
def test_other_shapes(heads, blocks, seed):
    params = random_params(blocks=blocks, seed=seed)
    tokens = list(np.random.default_rng(seed).integers(0, 11, 9))
    m = Model(params, heads)
    assert np.allclose(m.forward(tokens), slow_forward(params, heads, tokens))


@pytest.mark.concept("KV cache, prompt caching, and continuous batching")
def test_a_cache_can_be_continued_in_two_ways():
    m = Model(random_params(), heads=4)
    cache = None
    for token in (1, 2, 3):
        _, cache = m.step(token, cache)
    a, _ = m.step(4, cache)
    b, _ = m.step(5, cache)
    assert np.allclose(a, m.forward([1, 2, 3, 4])[-1]) and np.allclose(b, m.forward([1, 2, 3, 5])[-1])


def test_softmax_with_large_numbers():
    assert np.allclose(softmax(np.array([[1000.0, 1000.0]])), 0.5)


def test_one_token():
    params = random_params()
    assert np.allclose(Model(params, 4).forward([7]), slow_forward(params, 4, [7]))
