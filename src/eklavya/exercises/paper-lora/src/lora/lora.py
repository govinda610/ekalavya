import numpy as np


def init(d_in: int, d_out: int, r: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    raise NotImplementedError


def forward(x: np.ndarray, W: np.ndarray, A: np.ndarray, B: np.ndarray, alpha: float) -> np.ndarray:
    raise NotImplementedError


def gradients(x: np.ndarray, grad_out: np.ndarray, A: np.ndarray, B: np.ndarray, alpha: float) -> tuple[np.ndarray, np.ndarray]:
    raise NotImplementedError


def merge(W: np.ndarray, A: np.ndarray, B: np.ndarray, alpha: float) -> np.ndarray:
    raise NotImplementedError


def trainable_share(d_in: int, d_out: int, r: int) -> float:
    raise NotImplementedError
