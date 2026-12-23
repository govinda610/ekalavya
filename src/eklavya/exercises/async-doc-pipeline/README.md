# A pipeline that stays under the rate limit

You are loading thousands of documents through a summarising model. The model's provider allows only a few calls at a time, sometimes answers slowly and sometimes fails. The first version awaited one document after another and took all night.

## Your job

Write `summarise_all` in `src/pipeline/runner.py` so that every test in `tests/` passes. Run the tests with **Run tests**.

## What is in here

- `src/pipeline/runner.py`: the function to write, and the small `Result` it returns.
- `fakes/model.py`: a fake model whose answers, failures and hangs are scripted, and which records how many calls were in flight.

## Rules the pipeline must keep

1. At most `limit` calls are in flight at any moment, and it does use all `limit` places when there is enough work.
2. A call that takes longer than `timeout` seconds is given up and counts as a failed try.
3. A failed try (`ModelError` or a timeout) is tried again, up to `attempts` tries in all. Before try number n+1 it waits `backoff(n)` seconds by awaiting `sleep`. While it waits it does not hold one of the places.
4. Results come back in the order of the input, one `Result` per document. A document that never succeeds has `summary=None` and the last error's text; it does not stop the others.
5. Any other exception is a bug, not a flaky call: it is raised to the caller.
