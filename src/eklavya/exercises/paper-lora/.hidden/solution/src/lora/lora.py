import numpy as np


def init(d_in: int, d_out: int, r: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    return rng.normal(0, 0.01, (r, d_in)), np.zeros((d_out, r))


def forward(x: np.ndarray, W: np.ndarray, A: np.ndarray, B: np.ndarray, alpha: float) -> np.ndarray:
    return x @ W.T + (x @ A.T) @ B.T * (alpha / len(A))


def gradients(x: np.ndarray, grad_out: np.ndarray, A: np.ndarray, B: np.ndarray, alpha: float) -> tuple[np.ndarray, np.ndarray]:
    scale = alpha / len(A)
    down = x @ A.T                                   # (n, r)
    return (grad_out @ B).T @ x * scale, grad_out.T @ down * scale


def merge(W: np.ndarray, A: np.ndarray, B: np.ndarray, alpha: float) -> np.ndarray:
    return W + B @ A * (alpha / len(A))


def trainable_share(d_in: int, d_out: int, r: int) -> float:
    return r * (d_in + d_out) / (d_in * d_out)
