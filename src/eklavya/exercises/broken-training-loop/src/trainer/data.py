import numpy as np


def rings(n: int = 400, seed: int = 0) -> dict:
    """Three classes: which ring around the origin a point lies on. The validation set is shifted
    towards the outer ring, as real data often is."""
    rng = np.random.default_rng(seed)

    def points(n, share):
        y = rng.choice(3, n, p=share)
        angle, radius = rng.uniform(0, 2 * np.pi, n), 1.0 + 1.5 * y + rng.normal(0, 0.15, n)
        return np.stack([radius * np.cos(angle) * 5 + 3, radius * np.sin(angle)], axis=1), y

    x, y = points(n, [1 / 3, 1 / 3, 1 / 3])
    vx, vy = points(n // 2, [0.05, 0.15, 0.8])
    return {"x": x, "y": y, "vx": vx, "vy": vy}
