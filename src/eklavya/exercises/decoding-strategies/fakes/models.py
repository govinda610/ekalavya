import numpy as np


class TableModel:
    """The next token depends on the last one only: `table[last]` are the logits. The last id is eos."""

    def __init__(self, table):
        self.table = np.array(table, dtype=float)
        self.eos = len(table) - 1
        self.calls = 0

    def __call__(self, tokens: list[int]) -> np.ndarray:
        self.calls += 1
        return self.table[tokens[-1]].copy()


class FixedRandom:
    """rng.random() returns these numbers in order."""

    def __init__(self, *numbers):
        self.numbers = list(numbers)

    def random(self) -> float:
        return self.numbers.pop(0)
