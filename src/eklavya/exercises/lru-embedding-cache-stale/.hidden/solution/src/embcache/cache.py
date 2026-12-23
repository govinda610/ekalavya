import threading
from collections import OrderedDict


class EmbeddingCache:
    """Embeddings of the `capacity` most recently used documents.

    get() is called from many request threads at once. Embedding is a slow model call, so it
    happens outside the lock. When a document changes, the caller updates the store and then
    calls invalidate(doc_id).
    """

    def __init__(self, store, model, capacity: int = 128):
        self.store = store
        self.model = model
        self.capacity = capacity
        self._entries: OrderedDict = OrderedDict()  # doc_id -> vector, least recently used first
        self._lock = threading.Lock()

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def get(self, doc_id: str) -> tuple:
        with self._lock:
            if doc_id in self._entries:
                self._entries.move_to_end(doc_id)  # reading it counts as using it
                return self._entries[doc_id]
        version = self.store.version(doc_id)
        vector = self.model.embed(self.store.get(doc_id))  # slow: other threads keep going
        with self._lock:
            # only keep the vector if the document did not change while we were embedding it
            if self.store.version(doc_id) == version:
                self._entries[doc_id] = vector
                while len(self._entries) > self.capacity:
                    self._entries.popitem(last=False)  # drop the least recently used
        return vector

    def invalidate(self, doc_id: str) -> None:
        with self._lock:
            self._entries.pop(doc_id, None)
