import numpy as np


def split(y: np.ndarray, share: float, rng) -> tuple[np.ndarray, np.ndarray]:
    test = np.concatenate([rng.permutation(np.flatnonzero(y == c))[:round(share * np.sum(y == c))] for c in np.unique(y)])
    train = np.setdiff1d(np.arange(len(y)), test)
    return train, np.sort(test)


def nearest(x: np.ndarray, centres: np.ndarray) -> np.ndarray:
    return _distances(x, centres).argmin(axis=1)


def kmeans(x: np.ndarray, k: int, rng, rounds: int = 100) -> tuple[np.ndarray, np.ndarray, float]:
    centres = x[rng.choice(len(x), k, replace=False)].astype(float)
    labels = nearest(x, centres)
    for _ in range(rounds):
        own = _distances(x, centres)[np.arange(len(x)), labels]
        for c in range(k):
            if np.any(labels == c):
                centres[c] = x[labels == c].mean(axis=0)
            else:
                far = own.argmax()
                centres[c], own[far] = x[far], 0
        new = nearest(x, centres)
        if np.array_equal(new, labels):
            break
        labels = new
    return centres, labels, float(_distances(x, centres)[np.arange(len(x)), labels].sum())


def sigmoid(z: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-np.clip(z, -500, 500)))


def fit_logistic(x: np.ndarray, y: np.ndarray, rate: float = 0.5, steps: int = 500, l2: float = 0.0) -> tuple[np.ndarray, float]:
    w, b = np.zeros(x.shape[1]), 0.0
    for _ in range(steps):
        error = sigmoid(x @ w + b) - y
        w = w - rate * (x.T @ error / len(y) + l2 * w)
        b = b - rate * error.mean()
    return w, float(b)


def macro_f1(y: np.ndarray, guess: np.ndarray) -> float:
    scores = []
    for c in np.unique(y):
        hits = np.sum((y == c) & (guess == c))
        scores.append(2 * hits / (np.sum(y == c) + np.sum(guess == c)))
    return float(np.mean(scores))


def _distances(x: np.ndarray, centres: np.ndarray) -> np.ndarray:
    """Squared distance of every row to every centre, (rows, centres)."""
    return ((x[:, None, :] - centres[None, :, :]) ** 2).sum(axis=2)
