"""Run this file to see which documents get embedded again."""

from embcache.cache import EmbeddingCache
from embcache.store import DocumentStore
from fakes.embedder import FakeEmbedder

store = DocumentStore({"faq": "How do refunds work?", "terms": "Terms of service", "intro": "Welcome"})
model = FakeEmbedder()
cache = EmbeddingCache(store, model, capacity=2)

for doc_id in ["faq", "terms", "faq", "intro", "faq"]:  # "faq" is read all the time
    cache.get(doc_id)

print("documents sent to the model:", model.calls)
