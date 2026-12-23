# From stack samples to a timeline

A profiler looks at a running program now and then and writes down which functions are on the call stack. A timeline viewer wants something else: when each function started and when it ended.

## Your job

Write `to_events` in `src/profiler/trace.py`, then its stricter version with `min_samples`, so that every test in `tests/` passes. Run the tests with **Run tests**.

## Rules

1. A sample is `(time, stack)`; the stack lists function names from the outermost to the innermost. Samples are in order of time.
2. An event is `(kind, time, name)`, with kind `"start"` or `"end"`. A function starts at the first sample that shows it and ends at the first sample that no longer does.
3. Two samples show the same call as long as everything below it in the stack is also the same. `["main", "f"]` then `["main", "g", "f"]` is a different `f`.
4. At one time, ends come before starts. Inner functions end first; outer functions start first. So the events always nest properly.
5. What is still running after the last sample is not ended.
6. A function may call itself; each level is a call of its own.
7. With `min_samples=n`, a call only counts if it is there in `n` samples in a row. Its start is still the time of the first of them. Calls inside a call that does not count, do not count either. The output is sorted by time and follows rule 4.
