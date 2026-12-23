import pytest

from grad.train import Net, fit

XOR = [((0.0, 0.0), 0.0), ((0.0, 1.0), 1.0), ((1.0, 0.0), 1.0), ((1.0, 1.0), 0.0)]


@pytest.mark.concept("D3.4 Build a tiny autograd engine")
def test_learns_xor():
    net = Net()
    losses = fit(net, XOR, steps=600, rate=0.2)
    assert len(losses) == 600 and losses[0] > 0.1 and losses[-1] < 0.01, f"the loss went from {losses[0]:.3f} to {losses[-1]:.3f}"
    assert [round(net(x).data) for x, _ in XOR] == [0, 1, 1, 0]
