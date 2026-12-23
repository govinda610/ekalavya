import numpy as np

from trainer.model import Net
from trainer.optim import AdamW


def accuracy(net: Net, x: np.ndarray, y: np.ndarray) -> float:
    """The share of `x` the net labels correctly."""
    return float((net.forward(x).argmax(axis=1) == y).mean())


def train(data: dict, epochs: int = 20, batch: int = 32, rate: float = 0.01, hidden: int = 32,
          dropout: float = 0.2, decay: float = 0.01, seed: int = 0) -> dict:
    """Train on data["x"], data["y"]; measure on data["vx"], data["vy"] after every epoch."""
    rng = np.random.default_rng(seed)
    x = (data["x"] - data["x"].mean(axis=0)) / (data["x"].std(axis=0) + 1e-8)
    vx = (data["vx"] - data["vx"].mean(axis=0)) / (data["vx"].std(axis=0) + 1e-8)
    y, vy = data["y"], data["vy"]
    net = Net(x.shape[1], hidden, int(y.max()) + 1, dropout, rng)
    optim = AdamW(net.params, rate, decay)
    history = {"loss": [], "accuracy": []}
    for _ in range(epochs):
        order = np.random.permutation(len(x))
        x, labels = x[order], y
        losses = []
        for i in range(0, len(x) - batch, batch):
            losses.append(net.backward(net.forward(x[i:i + batch]), labels[i:i + batch]))
            optim.step(net.grads)
        net.clear_grads()
        history["loss"].append(float(np.mean(losses)))
        history["accuracy"].append(accuracy(net, vx, vy))
    return {"net": net, "steps": optim.t, "scaled_vx": vx, **history}
