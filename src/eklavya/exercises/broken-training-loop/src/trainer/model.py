import numpy as np


class Net:
    """x -> relu(x @ w1 + b1) -> dropout -> logits. `grads` collects gradients until it is cleared."""

    def __init__(self, inputs: int, hidden: int, classes: int, dropout: float, rng):
        self.params = {"w1": rng.normal(0, 1 / np.sqrt(inputs), (inputs, hidden)), "b1": np.zeros(hidden),
                       "w2": rng.normal(0, 1 / np.sqrt(hidden), (hidden, classes)), "b2": np.zeros(classes)}
        self.dropout, self.rng, self.training = dropout, rng, True
        self.clear_grads()

    def clear_grads(self) -> None:
        self.grads = {k: np.zeros_like(p) for k, p in self.params.items()}

    def forward(self, x: np.ndarray) -> np.ndarray:
        p = self.params
        inner = x @ p["w1"] + p["b1"]
        h = np.maximum(0, inner)
        keep = np.ones_like(h)
        if self.training and self.dropout:
            keep = (self.rng.random(h.shape) >= self.dropout) / (1 - self.dropout)
        self._seen = (x, inner, h * keep, keep)
        return h * keep @ p["w2"] + p["b2"]

    def backward(self, logits: np.ndarray, labels: np.ndarray) -> float:
        """Add the gradients of the mean cross-entropy to `grads`; return that loss."""
        x, inner, h, keep = self._seen
        e = np.exp(logits - logits.max(axis=1, keepdims=True))
        prob = e / e.sum(axis=1, keepdims=True)
        n = len(labels)
        loss = -np.log(prob[np.arange(n), labels] + 1e-12).mean()
        d = prob.copy()
        d[np.arange(n), labels] -= 1
        d /= n
        self.grads["w2"] += h.T @ d
        self.grads["b2"] += d.sum(axis=0)
        back = d @ self.params["w2"].T * keep * (inner > 0)
        self.grads["w1"] += x.T @ back
        self.grads["b1"] += back.sum(axis=0)
        return float(loss)
