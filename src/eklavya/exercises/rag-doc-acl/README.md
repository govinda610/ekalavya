# The assistant that quotes other people's files

An internal assistant searches company documents. Each document can be read by certain groups only. Yesterday someone in Sales was shown a paragraph from an HR salary file, and a person who had left the Finance group could still see its reports.

## Your job

Find and fix the bugs so that every test in `tests/` passes. Run the tests with **Run tests**.

## What is in here

- `src/docsearch/service.py`: `SearchService`, with `search` and `similar`. It caches answers because searching is slow.
- `src/docsearch/access.py`: `Directory`, which knows who is in which group, and the rule for who may read what.
- `fakes/store.py`: a small in-memory document store that counts how often it is searched.

## Rules the service must keep

1. Nobody ever receives a document they may not read: not from `search`, not from `similar`, not from the cache.
2. A person may read a document if they are in at least one of its groups. A document with no groups is private to its owner.
3. A change of groups takes effect on the next call.
4. `search(user, query, k)` returns `k` documents the user may read, if there are that many, however many forbidden ones rank higher.
5. The same person with the same groups asking the same thing again is served from the cache.
6. `similar` for a document the user may not read raises `PermissionError`.
