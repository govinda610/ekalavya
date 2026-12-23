# The agent that charges twice

A support agent pays for orders through a payment provider. The provider is flaky, so the agent retries. Customers are now reporting two charges for one order, and one customer says their declined card was tried four times.

## Your job

Find and fix the bugs so that every test in `tests/` passes. Run the tests with **Run tests**.

## What is in here

- `src/payments/agent.py`: the agent's `pay(order)`; it retries failed charges.
- `src/payments/retry.py`: which failures are worth retrying, and how long to wait between tries.
- `src/payments/errors.py`: the errors the provider can raise.
- `fakes/payment_api.py`: an in-memory payment provider. Tests script its failures. Like real providers, it accepts an *idempotency key*: a second request with a key it has seen returns the first charge instead of charging again.
- `fakes/clock.py`: a clock the tests control, so waiting between retries takes no real time.
- `demo.py`: a short scenario you can run with **Run file** to see the double charge.

## Things to think about

1. When the provider times out, the charge may or may not have gone through. How can a retry be safe either way?
2. Which failures can a retry fix, and which will fail the same way every time?

Tests in `tests/` are the visible ones. There are a few more hidden checks of the same behaviour.
