# Multi-head attention from scratch

The classic live round: 30 minutes, an empty file, batched attention with a mask. No framework, only NumPy, and you are expected to say every shape out loud.

## Your job

Write the four functions in `src/attn/attention.py`, in this order. `tests/test_1_single.py`, then `test_2_masks.py`, then `test_3_multi_head.py`. Run the tests with **Run tests**.

## Shapes

`B` texts, `T` tokens, width `D`, `H` heads of size `D / H`.

1. `softmax(x)`: over the last axis. Large numbers must not overflow.
2. `attend(q, k, v, mask=None)`: `q` is `(..., Tq, d)`, `k` and `v` are `(..., Tk, d)`. Returns `(output, weights)`. `weights` is `softmax(q @ k^T / sqrt(d))`. `mask` is boolean, broadcastable to `(..., Tq, Tk)`, and `True` means "may look". A row that may look at nothing gets weights of 0, not NaN.
3. `causal_mask(T, lengths=None)`: which token may look at which. Without `lengths`: `(T, T)`, itself and earlier ones. With `lengths`, the number of real tokens per text: `(B, 1, T, T)`, and nobody looks at padding.
4. `multi_head(x, weights, heads, mask=None)`: `weights` holds the `(D, D)` matrices `q`, `k`, `v`, `out`. Returns `(B, T, D)`. `heads` must divide `D`, otherwise `ValueError`.
