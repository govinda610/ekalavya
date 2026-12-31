import numpy as np
import pytest

from dpo.dpo import answer_logprob, log_softmax


def test_log_softmax():
    x = np.array([[1.0, 2, 3], [1000, 1000, 1000]])
    out = log_softmax(x)
    assert np.allclose(np.exp(out).sum(axis=-1), 1)
    assert np.allclose(out[1], -np.log(3))


@pytest.mark.concept("DPO and preference optimization without RL")
def test_scores_predict_the_next_token():
    logits = np.log(np.array([[[0.5, 0.25, 0.25], [0.1, 0.1, 0.8], [0.2, 0.6, 0.2]]]))
    tokens = np.array([[0, 1, 2]])
    everything = answer_logprob(logits, tokens, np.array([[True, True, True]]))
    assert np.allclose(everything, np.log(0.25) + np.log(0.8))
    only_the_last = answer_logprob(logits, tokens, np.array([[False, False, True]]))
    assert np.allclose(only_the_last, np.log(0.8))
