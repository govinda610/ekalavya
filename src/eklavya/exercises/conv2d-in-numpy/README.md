# Convolution, with loops and without

Asked in two steps: first make it work with loops, then make it fast. The follow-up is usually about output sizes, so be ready to say the formula.

## Your job

Write three functions in `src/conv/conv2d.py`. Run the tests with **Run tests**.

## Rules

1. `x` is `(N, C, H, W)`: images, channels, height, width. `w` is `(F, C, KH, KW)`: filters. `b` is `(F,)`. The result is `(N, F, H', W')`.
2. As in every deep-learning library, the filter is not flipped: the output is the sum of window times filter, plus the bias.
3. `padding` adds zeros on all four sides; `stride` is the step in both directions. `H' = (H + 2 * padding - KH) // stride + 1`.
4. `conv2d_loops` may use loops. `conv2d` gives the same result with no Python loop over pixels, and is at least 20 times faster on a real image.
5. If the filter does not fit, or the channels differ, raise `ValueError`.
6. `max_pool(x, size, stride=None)` takes the largest value of each window, per channel; `stride` defaults to `size`, and there is no padding.
