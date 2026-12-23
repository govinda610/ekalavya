# The transformer that cannot learn

A colleague wrote a small decoder-only transformer in NumPy. It runs, the shapes are right, and in training the loss barely moves. This is the shape of a much-reported ML coding round: first find the planted bugs, then make generation incremental.

## Your job

1. Fix `src/tinygpt/model.py` until `tests/test_1_bugs.py` passes.
2. Write `Model.step`, which generates with a cache, until `tests/test_2_cache.py` passes.

Run the tests with **Run tests**, or one file with the command `pytest tests/test_1_bugs.py`.

## What the model should be

Shapes: `T` tokens, width `D`, `H` heads of size `D / H`. There is no batch dimension.

1. Input: token embedding plus position embedding, one row per position 0, 1, 2 ...
2. Each block: `x = x + attention(norm1(x))`, then `x = x + mlp(norm2(x))`.
3. `norm` is layer norm over the last axis: subtract the mean, divide by `sqrt(variance + 1e-5)`, then scale and shift.
4. Attention: split into heads, `scores = q @ k.T / sqrt(D / H)`, a token sees itself and earlier tokens only, softmax over the tokens being looked at, join the heads, then the output projection.
5. MLP: two linear layers with ReLU in between.
6. Output: a last `norm`, then logits with the token embedding matrix (shared weights).

**The cache.** `step(token, cache)` takes one token id and the cache (`None` at the beginning), and returns `(logits for the next token, new cache)`. It must give the same logits as running `forward` on the whole text, and its cost must not grow with everything recomputed: `attention` may be called with one new token only.
