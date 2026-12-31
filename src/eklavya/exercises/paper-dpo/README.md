# Build the paper: Direct Preference Optimization

From "Direct Preference Optimization" (Rafailov and others, 2023). People said which of two answers they prefer. DPO teaches the model from those pairs with one loss, and no reward model.

## Your job

Write the four functions in `src/dpo/dpo.py`, one at a time, in this order. Run the tests with **Run tests**.

## The pieces

`logits` is `(B, T, V)`: for each text and position, a score for every word that could come next. `tokens` is `(B, T)`: the text itself. `answer` is `(B, T)`, true where a token belongs to the answer and false for the question and the padding.

1. `log_softmax(x)`: over the last axis. Large numbers must not overflow.
2. `answer_logprob(logits, tokens, answer)`: the log-probability of each whole answer, shape `(B,)`. The scores at position `t` predict the token at `t + 1`. Only answer tokens count.
3. `dpo_loss(chosen, rejected, ref_chosen, ref_rejected, beta)`: each input is `(B,)`, the log-probabilities of the preferred and the other answer, under the model being trained and under the frozen copy (`ref`). For each pair take `margin = (chosen - ref_chosen) - (rejected - ref_rejected)`; the loss is the mean of `-log(sigmoid(beta * margin))`. Very large margins, either way, must give a finite number.
4. `dpo_gradient(chosen, rejected, ref_chosen, ref_rejected, beta)`: the gradient of that loss for `chosen` and for `rejected`, as two `(B,)` arrays. This shows what the loss does: push one up and the other down, and stop pushing once the pair is learned.

The paper: https://arxiv.org/abs/2305.18290
