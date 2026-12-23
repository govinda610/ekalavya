import random

from grad.value import Value


class Net:
    """Two inputs, one hidden layer with tanh, one output."""

    def __init__(self, hidden: int = 6, seed: int = 0):
        rng = random.Random(seed)
        self.w = [[Value(rng.uniform(-1, 1)) for _ in range(2)] for _ in range(hidden)]
        self.b = [Value(rng.uniform(-1, 1)) for _ in range(hidden)]
        self.v = [Value(rng.uniform(-1, 1)) for _ in range(hidden)]
        self.c = Value(0.0)

    def parameters(self) -> list[Value]:
        return [p for row in self.w for p in row] + self.b + self.v + [self.c]

    def __call__(self, x: tuple[float, float]) -> Value:
        out = self.c
        for w, b, v in zip(self.w, self.b, self.v):
            out = out + v * (w[0] * x[0] + w[1] * x[1] + b).tanh()
        return out


def fit(net: Net, data: list[tuple[tuple[float, float], float]], steps: int, rate: float) -> list[float]:
    """Gradient descent on the mean squared error. Returns the loss before each step."""
    raise NotImplementedError
