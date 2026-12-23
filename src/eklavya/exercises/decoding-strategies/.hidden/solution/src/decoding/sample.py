import numpy as np


def greedy(model, prompt: list[int], max_new: int) -> list[int]:
    tokens = list(prompt)
    for _ in range(max_new):
        tokens.append(int(np.argmax(model(tokens))))
        if tokens[-1] == model.eos:
            break
    return tokens[len(prompt):]


def probabilities(logits: np.ndarray, temperature: float = 1.0, top_k: int | None = None,
                  top_p: float | None = None) -> np.ndarray:
    logits = np.asarray(logits, dtype=float)
    if temperature == 0:
        return np.eye(len(logits))[np.argmax(logits)]
    logits = logits / temperature
    order = np.argsort(-logits, kind="stable")       # most likely first, ties by id
    keep = np.zeros(len(logits), dtype=bool)
    keep[order[:top_k]] = True
    p = _softmax(np.where(keep, logits, -np.inf))
    if top_p is not None:
        before = np.cumsum(p[order]) - p[order]      # the probability of everything more likely
        kept = before < top_p
        kept[0] = True
        p[order[~kept]] = 0
        p /= p.sum()
    return p


def generate(model, prompt: list[int], max_new: int, rng, temperature: float = 1.0, top_k: int | None = None,
             top_p: float | None = None, repetition_penalty: float = 1.0) -> list[int]:
    tokens = list(prompt)
    for _ in range(max_new):
        logits = np.array(model(tokens), dtype=float)
        used = list(set(tokens))
        logits[used] = np.where(logits[used] > 0, logits[used] / repetition_penalty, logits[used] * repetition_penalty)
        cumulative = np.cumsum(probabilities(logits, temperature, top_k, top_p))
        # rounding can leave the last sum a hair under 1
        token = int(np.searchsorted(cumulative, rng.random() * cumulative[-1], side="right"))
        tokens.append(token)
        if token == model.eos:
            break
    return tokens[len(prompt):]


def _softmax(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - x.max())
    return e / e.sum()
