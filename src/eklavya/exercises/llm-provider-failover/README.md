# When the model provider goes down

Your product talks to three model providers. Last night the first one was down for an hour, and every request waited 30 seconds for it before trying the next. Requests that were simply wrong were sent to all three, and paid for three times.

## Your job

Write `Breaker` in `src/router/breaker.py` and `Router` in `src/router/router.py` so that every test in `tests/` passes. Run the tests with **Run tests**.

## Rules

1. `Router(providers, clock).ask(prompt)` tries the providers in order and returns `Answer(text, provider, tried)`, `tried` being the names called, in order.
2. `Overloaded` and `Unreachable` are the provider's fault: try the next one. `Overloaded` may carry `retry_after`; until that many seconds have passed, that provider is not called.
3. `BadRequest` is the caller's fault: raise it at once, do not try others, and do not hold it against the provider.
4. Each provider has a `Breaker`. After `limit` failures in a row it opens, and the provider is not called for `rest` seconds. Then it is half open: one request may try. If that works the breaker closes, if it fails it rests again, twice as long as the last time, at most `max_rest`. A success resets everything.
5. While a half-open try is running, other requests do not call that provider.
6. If nobody could answer, raise `AllFailed` with `reasons`, `{provider name: text}`, for all providers, including the ones not called (`"resting"`).
