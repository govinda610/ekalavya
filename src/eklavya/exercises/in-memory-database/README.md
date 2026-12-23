# An in-memory database, in four levels

This is the shape of a common online assessment: one class that grows over four levels, 90 minutes, no AI and nothing to look up. Each level keeps everything before it working. Speed matters more than beauty, but level 4 punishes a design that threw information away.

## Your job

Write `Database` in `src/memdb/database.py`, one level at a time. `tests/test_level1.py` to `test_level4.py` check each level. Run the tests with **Run tests**, or one level with the command `pytest tests/test_level1.py`.

## The database

A record has a key and named fields. All times are whole numbers that you are given; they never go down.

**Level 1.** `set(key, field, value)`. `get(key, field)` returns the value or `None`. `delete(key, field)` returns whether it was there. A record without fields does not exist.

**Level 2.** `scan(key)` returns the record as text, `"a(1), b(2)"`, fields in alphabetical order, or `""`. `scan(key, prefix)` keeps only fields starting with `prefix`.

**Level 3.** `set_at(key, field, value, now, ttl=None)`, `get_at(key, field, now)`, `delete_at(key, field, now)` and `scan_at(key, now, prefix="")`. With a `ttl` the value exists from `now` up to but not including `now + ttl`. Setting a field again replaces the value and its ttl. Values set without a time never expire and exist from time 0. A test uses either the timed or the untimed calls after its first timed call, never both.

**Level 4.** `get_when(key, field, now, at)` answers at time `now` what `get_at` would have returned at the earlier time `at`, after everything that had happened up to and including `at`. `rollback(now, at)` makes the database what it was at time `at`: every value that existed then exists again, with the time to live it had left then, counted from `now`. Values set after `at` are gone.
