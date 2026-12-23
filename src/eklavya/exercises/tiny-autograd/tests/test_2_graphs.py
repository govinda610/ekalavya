import pytest

from grad.value import Value


@pytest.mark.concept("D3.3 Forward vs reverse mode automatic differentiation")
def test_a_value_used_many_times():
    a = Value(3.0)
    b = a * a
    c = b * b + b + a          # a^4 + a^2 + a
    c.backward()
    assert a.grad == pytest.approx(4 * 27 + 6 + 1) and b.grad == pytest.approx(19) and c.grad == 1


def test_the_same_value_on_both_sides():
    a = Value(5.0)
    (a + a).backward()
    assert a.grad == 2


def test_a_long_chain():
    x = y = Value(1.0)
    for _ in range(5000):
        y = y + 0.001
    y.backward()
    assert x.grad == 1


def test_gradients_add_up_over_calls():
    a = Value(2.0)
    b = a * a
    b.backward(); b.backward()
    assert a.grad == pytest.approx(8), "twice the call, twice the gradient"
