# Build the paper: LoRA

From "LoRA: Low-Rank Adaptation of Large Language Models" (Hu and others, 2021). A large layer is frozen. Next to it you train two thin matrices whose product is the change. You will build that layer, train it by hand and merge it back.

## Your job

Write the five functions in `src/lora/lora.py`, one at a time, in this order. Each has its own test file. Run the tests with **Run tests**.

## The pieces

The frozen weight `W` is `(d_out, d_in)`. `A` is `(r, d_in)` and `B` is `(d_out, r)`, where `r` is the rank. A batch `x` is `(n, d_in)`.

1. `init(d_in, d_out, r, rng)`: returns `(A, B)`. `A` is random, from `rng.normal`, with a standard deviation of 0.01. `B` is all zeros, so training starts from exactly the old model.
2. `forward(x, W, A, B, alpha)`: the old output plus the change, scaled by `alpha / r`. Never build the full `(d_out, d_in)` change here: that is the point of the method.
3. `gradients(x, grad_out, A, B, alpha)`: given `grad_out`, the gradient of the loss for each output `(n, d_out)`, return `(grad_A, grad_B)`. `W` is frozen and gets none.
4. `merge(W, A, B, alpha)`: one ordinary weight that gives the same outputs. Leave `W` itself unchanged, so another task's change can be merged into it later.
5. `trainable_share(d_in, d_out, r)`: trained numbers divided by the numbers in `W`.

The paper: https://arxiv.org/abs/2106.09685
