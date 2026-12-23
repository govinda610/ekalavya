# The invoice reader that makes things up

A model reads invoices and answers with JSON. Usually it is right. Sometimes it wraps the JSON in chat, forgets a field, writes "1,200.00" where a number belongs, or returns totals that do not add up. All of it has been going straight into the accounts.

## Your job

Write `problems` in `src/invoices/check.py` and `extract` in `src/invoices/extract.py` so that every test in `tests/` passes. Run the tests with **Run tests**.

## What is in here

- `src/invoices/check.py`: `problems(data, text)`, which lists everything wrong with an answer.
- `src/invoices/extract.py`: `extract(text, model)`, which asks the model, checks the answer and lets it repair itself.
- `fakes/model.py`: a fake model that returns scripted answers and keeps the prompts it was given.

## The answer's shape

`{"number": str, "currency": "USD" | "EUR" | "INR", "lines": [{"item": str, "qty": int, "unit_cents": int}, ...], "total_cents": int}` with no other keys.

## Rules

1. `problems` returns one text per problem, and `[]` for a good answer. Each text starts with where the problem is: `number`, `currency`, `lines[0].qty`, `total_cents`, or `answer` if the whole thing is unusable (not an object).
2. Shape: every key is there, has the right type and there are no others (an extra key is reported at its own place, such as `discount` or `lines[1].note`). `true` is not a number. Texts are not empty, there is at least one line, `qty` is at least 1 and `unit_cents` at least 0.
3. Only when the shape is right, truth: `total_cents` is the sum of `qty * unit_cents`, and `number` appears in the invoice's text.
4. `extract` accepts JSON on its own, inside a ```` ```json ```` fence, or with words around it. If there is no JSON object, that is one problem: `answer: not JSON`.
5. If there are problems, it asks again, at most `repairs` times. The new prompt contains the invoice, the bad answer and every problem.
6. If the last answer is still bad, `extract` raises `ExtractionFailed` with the `problems` on it. It never returns unchecked data.
