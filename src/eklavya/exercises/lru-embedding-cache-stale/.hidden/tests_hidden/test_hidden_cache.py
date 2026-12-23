import threading

from embcache.cache import EmbeddingCache
from embcache.store import DocumentStore
from fakes.embedder import FakeEmbedder


def test_many_threads_never_exceed_capacity_or_mix_up_vectors():
    docs = {f"d{i}": f"text {i}" for i in range(20)}
    model = FakeEmbedder()
    cache = EmbeddingCache(DocumentStore(docs), model, capacity=8)
    wrong = []

    def reader(offset):
        for n in range(200):
            doc_id = f"d{(n + offset) % 20}"
            if cache.get(doc_id) != model.vector_for(docs[doc_id]):
                wrong.append(doc_id)

    threads = [threading.Thread(target=reader, args=(k,)) for k in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    assert not wrong
    assert len(cache) <= 8


def test_invalidating_one_document_keeps_the_others():
    store = DocumentStore({"a": "alpha", "b": "beta"})
    model = FakeEmbedder()
    cache = EmbeddingCache(store, model)
    cache.get("a"); cache.get("b")
    store.update("a", "alpha v2")
    cache.invalidate("a")
    cache.get("b")
    assert model.calls == ["alpha", "beta"]


def test_invalidate_of_an_unknown_document_is_harmless():
    cache = EmbeddingCache(DocumentStore({}), FakeEmbedder())
    cache.invalidate("missing")
    assert len(cache) == 0
