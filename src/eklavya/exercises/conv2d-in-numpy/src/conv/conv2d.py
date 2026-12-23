import numpy as np


def conv2d_loops(x: np.ndarray, w: np.ndarray, b: np.ndarray, stride: int = 1, padding: int = 0) -> np.ndarray:
    raise NotImplementedError


def conv2d(x: np.ndarray, w: np.ndarray, b: np.ndarray, stride: int = 1, padding: int = 0) -> np.ndarray:
    raise NotImplementedError


def max_pool(x: np.ndarray, size: int, stride: int | None = None) -> np.ndarray:
    raise NotImplementedError
