# A to-do engine in four parts

Each part brings new tests, and the old ones keep running. A quick hack in part 1 costs you part 3.

## Your job

Write `Engine` in `src/todo/engine.py`, part by part (`tests/test_1_items.py` to `test_4_retry.py`). Run the tests with **Run tests**.

## The engine

**Part 1.** `add(name, priority=0)`, `get(name)` returns `{"name", "priority", "state"}`, `update(name, priority)`. Unknown names raise `KeyError`; adding a name twice raises `ValueError`. A new item is `"ready"`.

**Part 2.** `depends(name, on)` makes one item wait for another. An item is `"blocked"` while something it depends on is not done. `start(name)` works for ready items only and makes them `"running"`; `finish(name)` works for running items only and makes them `"done"`; otherwise both raise `ValueError`. Only an item that was never started can get a new dependency (`ValueError`), and one that would close a circle raises `ValueError` and changes nothing.

**Part 3.** `fail(name)` works for running items. Everything that depends on it, directly or not, becomes `"skipped"`. `next()` returns the name of the ready item with the highest priority, the earliest added first when equal, or `None`.

**Part 4.** `retry(name)` works for failed items: it is ready again and what was skipped because of it is not, unless something else that failed still stands in the way. `order()` returns all names in an order that respects the dependencies, at each step taking what `next()` would take if everything succeeded and nothing had been started.
