import pytest

from grad.train import Net, fit
from grad.value import Value


def test_two_results_share_an_input():
    a = Value(2.0)
    p, q = a * 3, a ** 2
    p.backward(); q.backward()
    assert a.grad == pytest.approx(7)


def test_relu_at_zero_and_below():
    for x in (0.0, -2.0):
        a = Value(x)
        a.relu().backward()
        assert a.grad == 0


def test_a_diamond_with_unequal_paths():
    a = Value(1.5)
    long = ((a * 2).tanh() * 3).exp()
    out = long * a + a
    out.backward()
    h = 1e-6
    f = lambda x: ((Value(x) * 2).tanh() * 3).exp().data * x + x
    assert a.grad == pytest.approx((f(1.5 + h) - f(1.5 - h)) / (2 * h), rel=1e-4)


def test_the_loss_never_carries_old_gradients():
    data = [((1.0, 2.0), 0.5), ((-1.0, 0.5), -0.5)]
    one, two = Net(seed=4), Net(seed=4)
    fit(one, data, 10, 0.05)
    for _ in range(10):
        fit(two, data, 1, 0.05)
    assert [p.data for p in one.parameters()] == pytest.approx([p.data for p in two.parameters()])


def test_backward_from_an_input():
    a = Value(4.0)
    a.backward()
    assert a.grad == 1
