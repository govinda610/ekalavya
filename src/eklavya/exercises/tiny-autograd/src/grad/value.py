import math


class Value:
    def __init__(self, data: float, parents: tuple = ()):
        self.data = float(data)
        self.grad = 0.0

    def __repr__(self) -> str:
        return f"Value({self.data:.4g}, grad={self.grad:.4g})"

    def __add__(self, other):
        raise NotImplementedError

    def __mul__(self, other):
        raise NotImplementedError

    def __pow__(self, n: float):
        raise NotImplementedError

    def exp(self):
        raise NotImplementedError

    def log(self):
        raise NotImplementedError

    def tanh(self):
        raise NotImplementedError

    def relu(self):
        raise NotImplementedError

    # the other operators can all be written with the ones above

    def backward(self) -> None:
        """Add the derivative of this value to the `grad` of everything it was made from."""
        raise NotImplementedError
