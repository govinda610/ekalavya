import math


class Value:
    def __init__(self, data: float, parents: tuple = ()):
        self.data = float(data)
        self.grad = 0.0
        self._parents = parents        # (input, derivative of this value by that input), ...

    def __repr__(self) -> str:
        return f"Value({self.data:.4g}, grad={self.grad:.4g})"

    def __add__(self, other):
        other = _value(other)
        return Value(self.data + other.data, ((self, 1.0), (other, 1.0)))

    def __mul__(self, other):
        other = _value(other)
        return Value(self.data * other.data, ((self, other.data), (other, self.data)))

    def __pow__(self, n: float):
        return Value(self.data ** n, ((self, n * self.data ** (n - 1)),))

    def exp(self):
        e = math.exp(self.data)
        return Value(e, ((self, e),))

    def log(self):
        return Value(math.log(self.data), ((self, 1 / self.data),))

    def tanh(self):
        t = math.tanh(self.data)
        return Value(t, ((self, 1 - t * t),))

    def relu(self):
        return Value(max(0.0, self.data), ((self, 1.0 if self.data > 0 else 0.0),))

    # the other operators can all be written with the ones above
    __radd__ = __add__
    __rmul__ = __mul__

    def __neg__(self):
        return self * -1

    def __sub__(self, other):
        return self + -_value(other)

    def __rsub__(self, other):
        return _value(other) - self

    def __truediv__(self, other):
        return self * _value(other) ** -1

    def __rtruediv__(self, other):
        return _value(other) / self

    def backward(self) -> None:
        """Add the derivative of this value to the `grad` of everything it was made from."""
        order, seen, stack = [], set(), [(self, False)]
        while stack:                                   # depth first, without recursion
            v, inputs_done = stack.pop()
            if inputs_done:
                order.append(v)
            elif id(v) not in seen:
                seen.add(id(v))
                stack.append((v, True))
                stack += [(p, False) for p, _ in v._parents]
        flowing = {id(self): 1.0}                      # this call's gradients, apart from earlier ones
        for v in reversed(order):
            g = flowing[id(v)]
            v.grad += g
            for p, d in v._parents:
                flowing[id(p)] = flowing.get(id(p), 0.0) + g * d


def _value(x) -> Value:
    return x if isinstance(x, Value) else Value(x)
