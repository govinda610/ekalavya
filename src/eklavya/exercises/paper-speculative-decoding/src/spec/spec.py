from collections.abc import Callable

import numpy as np

Model = Callable[[list[int]], np.ndarray]


def sample(probs: np.ndarray, rng: np.random.Generator) -> int:
    raise NotImplementedError


def accept(token: int, p: np.ndarray, q: np.ndarray, rng: np.random.Generator) -> bool:
    raise NotImplementedError


def leftover(p: np.ndarray, q: np.ndarray) -> np.ndarray:
    raise NotImplementedError


def step(tokens: list[int], small: Model, large: Model, k: int, rng: np.random.Generator) -> list[int]:
    raise NotImplementedError
