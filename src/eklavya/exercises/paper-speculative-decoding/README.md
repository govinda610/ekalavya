# Build the paper: speculative decoding

From "Fast Inference from Transformers via Speculative Decoding" (Leviathan and others, 2022). A small, quick model guesses a few words ahead. The large model checks them all in one go and keeps the ones it can stand behind. The surprise is that the text is exactly as likely as if the large model had written it alone.

## Your job

Write the four functions in `src/spec/spec.py`, one at a time, in this order. Run the tests with **Run tests**.

## The pieces

A model is a function: give it a list of tokens, and it returns the probabilities of the next one, shape `(V,)`. `rng.random()` gives a number from 0 up to 1.

1. `sample(probs, rng)`: draw one token using a single `rng.random()`. Token `i` comes out with probability `probs[i]`.
2. `accept(token, p, q, rng)`: `p` is the large model's probabilities and `q` the small one's. Keep the guess with probability `min(1, p[token] / q[token])`, using a single `rng.random()`.
3. `leftover(p, q)`: after a refusal, draw from what the small model did not offer enough of: `max(0, p - q)`, scaled to add up to 1. If nothing is left, return `p`.
4. `step(tokens, small, large, k, rng)`: one round. The small model guesses `k` tokens, one after another. Check them in order. At the first refusal, add one token drawn from `leftover` and stop. If all `k` are kept, add one more token drawn from the large model. Returns only the new tokens, from 1 to `k + 1` of them, and leaves `tokens` unchanged.

The paper: https://arxiv.org/abs/2211.17192
