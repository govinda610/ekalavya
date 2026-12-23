import threading


class DocumentStore:
    """Documents by id. Every update bumps the document's version number."""

    def __init__(self, docs: dict[str, str] | None = None):
        self._lock = threading.Lock()
        self._docs = dict(docs or {})
        self._versions = {doc_id: 1 for doc_id in self._docs}

    def get(self, doc_id: str) -> str:
        with self._lock:
            return self._docs[doc_id]

    def version(self, doc_id: str) -> int:
        with self._lock:
            return self._versions.get(doc_id, 0)

    def update(self, doc_id: str, text: str) -> None:
        with self._lock:
            self._docs[doc_id] = text
            self._versions[doc_id] = self._versions.get(doc_id, 0) + 1
