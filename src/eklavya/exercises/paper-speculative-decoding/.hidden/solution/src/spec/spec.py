from collections.abc import Callable

import numpy as np

Model = Callable[[list[int]], np.ndarray]


def sample(probs: np.ndarray, rng: np.random.Generator) -> int:
    edges = np.cumsum(probs)
    return int(np.searchsorted(edges, rng.random() * edges[-1], side="right"))


def accept(token: int, p: np.ndarray, q: np.ndarray, rng: np.random.Generator) -> bool:
    return bool(rng.random() * q[token] < p[token])


def leftover(p: np.ndarray, q: np.ndarray) -> np.ndarray:
    rest = np.maximum(0, p - q)
    return rest / rest.sum() if rest.sum() > 0 else p


def step(tokens: list[int], small: Model, large: Model, k: int, rng: np.random.Generator) -> list[int]:
    guesses, offered = [], []
    for _ in range(k):
        offered.append(small([*tokens, *guesses]))
        guesses.append(sample(offered[-1], rng))
    for i, (guess, q) in enumerate(zip(guesses, offered)):
        p = large([*tokens, *guesses[:i]])
        if not accept(guess, p, q, rng):
            return [*guesses[:i], sample(leftover(p, q), rng)]
    return [*guesses, sample(large([*tokens, *guesses]), rng)]
