import numpy as np


def log_softmax(x: np.ndarray) -> np.ndarray:
    raise NotImplementedError


def answer_logprob(logits: np.ndarray, tokens: np.ndarray, answer: np.ndarray) -> np.ndarray:
    raise NotImplementedError


def dpo_loss(chosen: np.ndarray, rejected: np.ndarray, ref_chosen: np.ndarray, ref_rejected: np.ndarray, beta: float) -> float:
    raise NotImplementedError


def dpo_gradient(chosen: np.ndarray, rejected: np.ndarray, ref_chosen: np.ndarray, ref_rejected: np.ndarray,
                 beta: float) -> tuple[np.ndarray, np.ndarray]:
    raise NotImplementedError
