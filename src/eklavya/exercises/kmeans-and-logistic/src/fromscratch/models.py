import numpy as np


def split(y: np.ndarray, share: float, rng) -> tuple[np.ndarray, np.ndarray]:
    raise NotImplementedError


def nearest(x: np.ndarray, centres: np.ndarray) -> np.ndarray:
    raise NotImplementedError


def kmeans(x: np.ndarray, k: int, rng, rounds: int = 100) -> tuple[np.ndarray, np.ndarray, float]:
    raise NotImplementedError


def sigmoid(z: np.ndarray) -> np.ndarray:
    raise NotImplementedError


def fit_logistic(x: np.ndarray, y: np.ndarray, rate: float = 0.5, steps: int = 500, l2: float = 0.0) -> tuple[np.ndarray, float]:
    raise NotImplementedError


def macro_f1(y: np.ndarray, guess: np.ndarray) -> float:
    raise NotImplementedError
