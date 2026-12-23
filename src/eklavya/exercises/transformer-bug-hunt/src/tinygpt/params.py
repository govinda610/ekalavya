import numpy as np


def random_params(vocabulary=11, width=16, blocks=2, positions=32, seed=0) -> dict:
    """Random weights in the shape the model expects."""
    rng = np.random.default_rng(seed)

    def w(*shape):
        return rng.normal(0, 0.4, shape)

    def norm():
        return {"scale": 1 + w(width) / 4, "shift": w(width) / 4}

    return {
        "tokens": w(vocabulary, width), "positions": w(positions, width), "norm": norm(),
        "blocks": [{
            "norm1": norm(), "norm2": norm(),
            "attention": {name: w(width, width) for name in ("q", "k", "v", "out")},
            "mlp": {"up": w(width, 4 * width), "up_bias": w(4 * width), "down": w(4 * width, width), "down_bias": w(width)},
        } for _ in range(blocks)],
    }
