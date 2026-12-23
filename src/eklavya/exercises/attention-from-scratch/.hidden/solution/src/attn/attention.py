import numpy as np


def softmax(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - x.max(axis=-1, keepdims=True))
    return e / e.sum(axis=-1, keepdims=True)


def attend(q: np.ndarray, k: np.ndarray, v: np.ndarray, mask: np.ndarray | None = None):
    scores = q @ np.swapaxes(k, -1, -2) / np.sqrt(q.shape[-1])          # (..., Tq, Tk)
    if mask is not None:
        scores = np.where(mask, scores, -1e30)
    weights = softmax(scores)
    if mask is not None:
        weights = np.where(mask, weights, 0.0)
    return weights @ v, weights


def causal_mask(T: int, lengths: list[int] | None = None) -> np.ndarray:
    mask = np.tril(np.ones((T, T), dtype=bool))
    if lengths is None:
        return mask
    real = np.arange(T) < np.array(lengths)[:, None]                    # (B, T)
    return mask & real[:, None, None, :]


def multi_head(x: np.ndarray, weights: dict, heads: int, mask: np.ndarray | None = None) -> np.ndarray:
    B, T, D = x.shape
    if D % heads:
        raise ValueError(f"{heads} heads do not divide a width of {D}")

    def split(m):
        return m.reshape(B, T, heads, D // heads).transpose(0, 2, 1, 3)  # (B, H, T, D/H)

    q, k, v = (split(x @ weights[name]) for name in ("q", "k", "v"))
    out, _ = attend(q, k, v, mask)
    return out.transpose(0, 2, 1, 3).reshape(B, T, D) @ weights["out"]
