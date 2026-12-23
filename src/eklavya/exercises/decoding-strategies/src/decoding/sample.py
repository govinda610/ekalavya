import numpy as np


def greedy(model, prompt: list[int], max_new: int) -> list[int]:
    raise NotImplementedError


def probabilities(logits: np.ndarray, temperature: float = 1.0, top_k: int | None = None,
                  top_p: float | None = None) -> np.ndarray:
    raise NotImplementedError


def generate(model, prompt: list[int], max_new: int, rng, temperature: float = 1.0, top_k: int | None = None,
             top_p: float | None = None, repetition_penalty: float = 1.0) -> list[int]:
    raise NotImplementedError
