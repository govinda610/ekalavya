import pytest

from embcache.cache import EmbeddingCache
from embcache.store import DocumentStore
from fakes.embedder import FakeEmbedder


def make(docs, capacity=4):
    store = DocumentStore(docs)
    model = FakeEmbedder()
    return EmbeddingCache(store, model, capacity), store, model


def test_a_second_read_does_not_call_the_model():
    cache, _, model = make({"a": "alpha"})
    assert cache.get("a") == cache.get("a") == model.vector_for("alpha")
    assert model.calls == ["alpha"]


def test_full_cache_drops_the_oldest_entry():
    cache, _, model = make({"a": "alpha", "b": "beta", "c": "gamma"}, capacity=2)
    cache.get("a"); cache.get("b"); cache.get("c")
    assert len(cache) == 2
    cache.get("a")  # "a" was dropped, so this is a miss
    assert model.calls == ["alpha", "beta", "gamma", "alpha"]


@pytest.mark.concept("DS&A: linked lists, stacks, queues")
def test_reading_an_entry_keeps_it_in_the_cache():
    cache, _, model = make({"a": "alpha", "b": "beta", "c": "gamma"}, capacity=2)
    cache.get("a"); cache.get("b")
    cache.get("a")  # "a" is now the most recently used, so "b" should go next
    cache.get("c")
    cache.get("a")
    assert model.calls == ["alpha", "beta", "gamma"], "a document read a moment ago was dropped"


def test_invalidate_then_get_returns_the_new_text():
    cache, store, model = make({"a": "alpha"})
    cache.get("a")
    store.update("a", "alpha v2")
    cache.invalidate("a")
    assert cache.get("a") == model.vector_for("alpha v2")
