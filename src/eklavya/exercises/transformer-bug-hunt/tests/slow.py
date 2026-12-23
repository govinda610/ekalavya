"""The same model written with plain loops, straight from the README. Slow, and right."""
import math

import numpy as np


def slow_norm(row, p):
    mean = sum(row) / len(row)
    var = sum((v - mean) ** 2 for v in row) / len(row)
    return np.array([(v - mean) / math.sqrt(var + 1e-5) * s + t for v, s, t in zip(row, p["scale"], p["shift"])])


def slow_attention(x, p, heads):
    T, D = x.shape
    size = D // heads
    q, k, v = x @ p["q"], x @ p["k"], x @ p["v"]
    out = np.zeros((T, D))
    for h in range(heads):
        part = slice(h * size, (h + 1) * size)
        for t in range(T):
            scores = [float(q[t, part] @ k[s, part]) / math.sqrt(size) for s in range(t + 1)]
            top = max(scores)
            weights = [math.exp(s - top) for s in scores]
            for s in range(t + 1):
                out[t, part] += weights[s] / sum(weights) * v[s, part]
    return out @ p["out"]


def slow_forward(params, heads, tokens):
    x = np.array([params["tokens"][t] + params["positions"][i] for i, t in enumerate(tokens)])
    for b in params["blocks"]:
        x = x + slow_attention(np.array([slow_norm(r, b["norm1"]) for r in x]), b["attention"], heads)
        m = b["mlp"]
        inner = np.array([slow_norm(r, b["norm2"]) for r in x]) @ m["up"] + m["up_bias"]
        x = x + np.where(inner > 0, inner, 0) @ m["down"] + m["down_bias"]
    return np.array([slow_norm(r, params["norm"]) for r in x]) @ params["tokens"].T
