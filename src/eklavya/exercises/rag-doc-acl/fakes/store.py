class DocumentStore:
    """Ranks documents by how many words they share with a query. Knows nothing about access."""

    def __init__(self, docs: list[dict]):
        self._docs = {d["id"]: d for d in docs}
        self.searches = 0

    def get(self, doc_id: str) -> dict:
        return self._docs[doc_id]

    def rank(self, query: str) -> list[dict]:
        self.searches += 1
        words = set(query.lower().split())
        scored = [(len(words & set(d["text"].lower().split())), d["id"]) for d in self._docs.values()]
        return [self._docs[i] for score, i in sorted(scored, key=lambda p: (-p[0], p[1])) if score]
