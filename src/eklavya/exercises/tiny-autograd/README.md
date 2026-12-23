# A tiny autograd engine

Every deep-learning framework is this idea plus speed: do the arithmetic, remember what you did, then walk back and apply the chain rule. Plain Python, single numbers, no NumPy.

## Your job

Write `Value` in `src/grad/value.py`, then train a small network with it in `src/grad/train.py`. Run the tests with **Run tests**.

## Rules

1. `Value(x)` holds a number in `data` and, after `backward()`, the derivative of the result with respect to it in `grad` (0.0 before).
2. Supported: `+ - * /` between values and plain numbers in either order, `-v`, `v ** n` for a plain number `n`, `v.exp()`, `v.log()`, `v.tanh()`, `v.relu()`. The derivative of relu at 0 is 0.
3. `out.backward()` works for any graph: a value used many times collects all its gradients, and a chain of 5000 operations must not hit Python's recursion limit.
4. Calling `backward()` on two results adds up their gradients, as in PyTorch. Calling it twice on the same graph counts everything twice, but not more than twice.
5. `fit(net, data, steps, rate)` does plain gradient descent on the mean squared error over all of `data` and returns the loss before each step.
