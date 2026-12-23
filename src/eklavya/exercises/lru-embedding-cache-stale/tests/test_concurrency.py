import threading

import pytest

from embcache.cache import EmbeddingCache
from embcache.store import DocumentStore
from fakes.embedder import FakeEmbedder


def in_thread(fn, *args):
    t = threading.Thread(target=fn, args=args, daemon=True)
    t.start()
    return t


def test_a_hit_is_not_held_up_by_a_slow_miss():
    store = DocumentStore({"a": "alpha", "b": "beta"})
    model = FakeEmbedder()
    cache = EmbeddingCache(store, model)
    cache.get("b")
    gate = model.hold("alpha")
    slow = in_thread(cache.get, "a")
    try:
        assert gate.wait_started()
        got = []
        in_thread(lambda: got.append(cache.get("b"))).join(timeout=1)
        assert got, "get('b') had to wait for the slow embedding of 'a'"
    finally:
        gate.release()
        slow.join(timeout=2)


@pytest.mark.concept("Python concurrency: GIL mechanics, threading, multiprocessing, asyncio event loop, concurrent.futures")
def test_invalidate_during_a_slow_embedding_never_serves_the_old_vector():
    store = DocumentStore({"a": "old text"})
    model = FakeEmbedder()
    cache = EmbeddingCache(store, model)
    gate = model.hold("old text")
    reader = in_thread(cache.get, "a")  # misses and starts embedding the old text
    assert gate.wait_started()
    store.update("a", "new text")       # meanwhile the document is edited
    cache.invalidate("a")
    gate.release()
    reader.join(timeout=2)
    assert cache.get("a") == model.vector_for("new text"), "the cache kept the vector of the old text"


@pytest.mark.concept("Python concurrency: GIL mechanics, threading, multiprocessing, asyncio event loop, concurrent.futures")
def test_a_slow_old_embedding_does_not_overwrite_a_newer_one():
    store = DocumentStore({"a": "old text"})
    model = FakeEmbedder()
    cache = EmbeddingCache(store, model)
    gate = model.hold("old text")
    reader = in_thread(cache.get, "a")
    assert gate.wait_started()
    store.update("a", "new text")
    cache.invalidate("a")
    assert cache.get("a") == model.vector_for("new text")  # a fresh miss stores the new vector
    gate.release()                                         # then the slow, old one finishes
    reader.join(timeout=2)
    assert cache.get("a") == model.vector_for("new text"), "the old vector replaced the new one"
