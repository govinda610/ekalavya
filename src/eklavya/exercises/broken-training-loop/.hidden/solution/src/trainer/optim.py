import numpy as np


class AdamW:
    def __init__(self, params: dict, rate: float, decay: float = 0.0, b1: float = 0.9, b2: float = 0.999, eps: float = 1e-8):
        self.params, self.rate, self.decay, self.b1, self.b2, self.eps = params, rate, decay, b1, b2, eps
        self.m = {k: np.zeros_like(p) for k, p in params.items()}
        self.v = {k: np.zeros_like(p) for k, p in params.items()}
        self.t = 0

    def step(self, grads: dict) -> None:
        self.t += 1
        for k, p in self.params.items():
            g = grads[k]
            self.m[k] = self.b1 * self.m[k] + (1 - self.b1) * g
            self.v[k] = self.b2 * self.v[k] + (1 - self.b2) * g * g
            m = self.m[k] / (1 - self.b1 ** self.t)
            v = self.v[k] / (1 - self.b2 ** self.t)
            p -= self.rate * m / (np.sqrt(v) + self.eps) + self.rate * self.decay * p
