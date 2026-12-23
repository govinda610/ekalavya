import math

import pytest

from grad.value import Value


def slope(f, *xs):
    """The derivative by each input, measured by nudging it."""
    h = 1e-6
    return [(f(*[Value(x + h * (i == j)) for j, x in enumerate(xs)]).data
             - f(*[Value(x - h * (i == j)) for j, x in enumerate(xs)]).data) / (2 * h) for i in range(len(xs))]


@pytest.mark.parametrize("name, f, xs", [
    ("add and multiply", lambda a, b: a * b + a, (2.0, -3.0)),
    ("subtract and divide", lambda a, b: (a - b) / b, (2.0, -3.0)),
    ("numbers on both sides", lambda a: 2 / (1 - a) + 3 * a - 1, (0.3,)),
    ("powers", lambda a: a ** 3 + a ** -1, (1.7,)),
    ("exp log tanh", lambda a, b: (a.exp() + b * b).log() * b.tanh(), (0.4, 1.2)),
    ("relu", lambda a, b: (a * b).relu() + (-a).relu(), (2.0, 3.0)),
])
@pytest.mark.concept("D2.3 The multivariable chain rule, which is backpropagation")
def test_matches_a_measured_slope(name, f, xs):
    values = [Value(x) for x in xs]
    f(*values).backward()
    assert [v.grad for v in values] == pytest.approx(slope(f, *xs), rel=1e-4)


def test_the_values_themselves():
    a = Value(2.0)
    assert (a * 3 + 1).data == 7 and (1 - a).data == -1 and (a / 4).data == 0.5 and a.exp().data == pytest.approx(math.exp(2))
    assert a.grad == 0.0
