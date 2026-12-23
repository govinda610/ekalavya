import numpy as np


def softmax(x: np.ndarray) -> np.ndarray:
    """Softmax over the last axis."""
    e = np.exp(x - x.max(axis=-1, keepdims=True))
    return e / e.sum(axis=0, keepdims=True)


def norm(x: np.ndarray, p: dict) -> np.ndarray:
    mean = x.mean(axis=-1, keepdims=True)
    var = x.var(axis=-1, keepdims=True)
    return (x - mean) / np.sqrt(var + 1e-5) * p["scale"] + p["shift"]


def attention(x: np.ndarray, p: dict, heads: int, past: tuple | None = None) -> tuple[np.ndarray, tuple]:
    """Causal self-attention for the tokens in `x`. Returns the output and (keys, values).
    `past` is for the cache: the (keys, values) of the tokens before `x`."""
    T, D = x.shape
    size = D // heads

    def split(m):
        return m.reshape(heads, T, size)      # (heads, T, size)

    q, k, v = split(x @ p["q"]), split(x @ p["k"]), split(x @ p["v"])
    scores = q @ k.transpose(0, 2, 1) / np.sqrt(D)
    hidden = np.tril(np.ones((T, T), dtype=bool), k=-1)
    scores = np.where(hidden, -np.inf, scores)
    out = softmax(scores) @ v
    out = out.transpose(1, 0, 2).reshape(T, D)
    return out @ p["out"], (k, v)


def mlp(x: np.ndarray, p: dict) -> np.ndarray:
    return np.maximum(0, x @ p["up"] + p["up_bias"]) @ p["down"] + p["down_bias"]


class Model:
    def __init__(self, params: dict, heads: int):
        self.p = params
        self.heads = heads

    def forward(self, tokens: list[int]) -> np.ndarray:
        """Logits of shape (T, vocabulary): row t predicts the token after token t."""
        x = self.p["tokens"][tokens] + self.p["positions"][:len(tokens)]
        for block in self.p["blocks"]:
            x = x + attention(norm(x, block["norm1"]), block["attention"], self.heads)[0]
            x = mlp(norm(x, block["norm2"]), block["mlp"])
        return norm(x, self.p["norm"]) @ self.p["tokens"].T

    def step(self, token: int, cache: list | None) -> tuple[np.ndarray, list]:
        """Logits for the token after `token`, and the cache for the next call."""
        raise NotImplementedError
