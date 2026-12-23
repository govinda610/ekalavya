import numpy as np


def softmax(x: np.ndarray) -> np.ndarray:
    raise NotImplementedError


def attend(q: np.ndarray, k: np.ndarray, v: np.ndarray, mask: np.ndarray | None = None):
    raise NotImplementedError


def causal_mask(T: int, lengths: list[int] | None = None) -> np.ndarray:
    raise NotImplementedError


def multi_head(x: np.ndarray, weights: dict, heads: int, mask: np.ndarray | None = None) -> np.ndarray:
    raise NotImplementedError
