# The cache that remembers old documents

A search service keeps the embeddings of recently used documents in a small in-memory cache, because embedding a document is a slow model call. Users report two problems: search sometimes keeps matching the old text of a document long after it was edited, and documents they read all the time keep getting re-embedded.

## Your job

Find and fix the bugs so that every test in `tests/` passes. Run the tests with **Run tests**.

## What is in here

- `src/embcache/cache.py`: `EmbeddingCache`, a least-recently-used cache that many request threads call at once.
- `src/embcache/store.py`: `DocumentStore`, where documents live. Every update bumps the document's version number.
- `fakes/embedder.py`: a fake embedding model. It always gives the same vector for the same text, and a test can make one call wait, so threads can be lined up exactly without sleeping.
- `demo.py`: a short run you can start with **Run file**.

## Rules the cache must keep

1. Embedding is slow, so a miss for one document must not hold up `get()` for other documents.
2. After `store.update(doc_id, text)` and then `cache.invalidate(doc_id)`, `get(doc_id)` must never return the old vector again.
3. When the cache is full, the document used longest ago is dropped first. Reading a document counts as using it.

Tests in `tests/` are the visible ones. There are a few more hidden checks of the same rules.
