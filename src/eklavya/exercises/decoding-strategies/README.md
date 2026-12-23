# Greedy, top-k, top-p

You get a language model as a black box: give it token ids, it returns logits for the next one. Write the code that turns logits into text. Afterwards the interviewer asks why top-k can be both too strict and too loose, so think about it while you write.

## Your job

Write the functions in `src/decoding/sample.py`, in order: `test_1_greedy.py`, `test_2_filters.py`, `test_3_generate.py`. Run the tests with **Run tests**.

## Rules

1. `greedy(model, prompt, max_new)` appends the most likely token until it is `model.eos` or `max_new` tokens were added. Returns only the new tokens, `eos` included if it came. A tie goes to the lower id.
2. `probabilities(logits, temperature, top_k, top_p)` returns the distribution to draw from. The order is: temperature, then top-k, then top-p. `temperature=0` puts everything on the greedy token.
3. Top-k keeps the `k` most likely tokens; a tie at the border goes to the lower ids. `None` or a `k` larger than the vocabulary keeps all.
4. Top-p keeps the most likely tokens, one by one, until their probability adds up to at least `p`; the one that gets there is kept. At least one token is always kept. `None` keeps all.
5. `generate(...)` draws with `rng.random()` once per token: the first token (by id) whose cumulative probability is greater than the number drawn. It can also punish repetition: with `repetition_penalty=r`, the logits of tokens already in the prompt or the answer are divided by `r` if positive and multiplied by `r` if negative, before everything else.
