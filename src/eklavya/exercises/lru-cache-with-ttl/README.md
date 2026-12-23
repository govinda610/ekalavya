# An LRU cache, then with expiry, then for threads

Everybody has seen part 1. The later parts decide.

## Your job

Write `LRUCache` in `src/lru/cache.py`. Do part 1 once without `OrderedDict`, because you will be asked how it works. Run the tests with **Run tests**.

## Rules

**Part 1.** `LRUCache(capacity)`. `get(key, default=None)` and `put(key, value)` both count as using the entry. When the cache is full, the entry used longest ago goes. `len(cache)` and `key in cache` work and do not count as using. All of it in constant time. A capacity below 1 raises `ValueError`.

**Part 2.** `put(key, value, ttl=None)`: the entry is gone `ttl` seconds later (at exactly that time). `clock` is a function that returns the time, given to the constructor. `len` counts live entries only. When space is needed, expired entries go first, whatever their last use.

**Part 3.** `get_or_make(key, make, ttl=None)` returns the entry or stores and returns `make()`. Several threads may ask for the same missing key: `make` runs once, the others wait for its result. Other keys are not held up. If `make` raises, the error reaches the thread that ran it, nothing is stored, and one of the waiting threads tries itself. `hits` and `misses` count the `get` and `get_or_make` calls that found, or did not find, a live entry when they were made.
