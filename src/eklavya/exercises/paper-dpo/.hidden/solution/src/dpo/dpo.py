import numpy as np


def log_softmax(x: np.ndarray) -> np.ndarray:
    x = x - x.max(axis=-1, keepdims=True)
    return x - np.log(np.exp(x).sum(axis=-1, keepdims=True))


def answer_logprob(logits: np.ndarray, tokens: np.ndarray, answer: np.ndarray) -> np.ndarray:
    logp = log_softmax(logits[:, :-1])
    each = np.take_along_axis(logp, tokens[:, 1:, None], axis=-1)[..., 0]
    return np.where(answer[:, 1:], each, 0.0).sum(axis=1)


def _margin(chosen, rejected, ref_chosen, ref_rejected):
    return (chosen - ref_chosen) - (rejected - ref_rejected)


def dpo_loss(chosen: np.ndarray, rejected: np.ndarray, ref_chosen: np.ndarray, ref_rejected: np.ndarray, beta: float) -> float:
    return float(np.logaddexp(0, -beta * _margin(chosen, rejected, ref_chosen, ref_rejected)).mean())


def dpo_gradient(chosen: np.ndarray, rejected: np.ndarray, ref_chosen: np.ndarray, ref_rejected: np.ndarray,
                 beta: float) -> tuple[np.ndarray, np.ndarray]:
    z = beta * _margin(chosen, rejected, ref_chosen, ref_rejected)
    still_wrong = np.exp(-np.logaddexp(0, z))          # sigmoid(-z), without overflow
    push = beta * still_wrong / len(z)
    return -push, push
