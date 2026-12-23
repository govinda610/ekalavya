# The training run that will not learn

A small classifier in plain NumPy. Its author says the training loss goes down "a bit", the validation accuracy jumps around from call to call, and results are never the same twice, although there is a seed.

## Your job

Find and fix the bugs so that every test in `tests/` passes. Run the tests with **Run tests**.

## What is in here

- `src/trainer/loop.py`: `train` and `accuracy`.
- `src/trainer/model.py`: a two-layer network with dropout, and its gradients. This file is right.
- `src/trainer/optim.py`: `AdamW`.

## What it should do

1. Every epoch goes through all training examples once, in a new random order, in batches. A last, smaller batch counts too.
2. The gradients of a batch are used for that batch only.
3. AdamW, for step `t = 1, 2, ...`: `m = b1*m + (1-b1)*g`; `v = b2*v + (1-b2)*g*g`; `p -= rate * (m/(1-b1^t)) / (sqrt(v/(1-b2^t)) + eps)`, and separately `p -= rate * decay * p`, with the value of `p` from before the step.
4. Dropout is on during training steps and off when measuring.
5. The inputs are scaled with the mean and spread of the training set, for both sets.
6. The same seed gives exactly the same run.
