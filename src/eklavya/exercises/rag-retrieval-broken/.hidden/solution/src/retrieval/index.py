import math

from retrieval.chunker import chunk_words


def similarity(a: dict[str, float], b: dict[str, float]) -> float:
    """How close two embeddings are. Embeddings are sparse: {dimension: value}."""
    dot = sum(value * b.get(key, 0.0) for key, value in a.items())
    length = math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values()))
    return dot / length if length else 0.0


class Index:
    def __init__(self, embedder, size: int = 8, overlap: int = 3):
        self.embedder = embedder
        self.size = size
        self.overlap = overlap
        self.chunks: list[tuple[str, dict[str, float]]] = []  # (document id, embedding)

    def add(self, doc_id: str, text: str) -> None:
        for chunk in chunk_words(text, self.size, self.overlap):
            self.chunks.append((doc_id, self.embedder.embed(chunk)))

    def search(self, question: str, k: int = 3) -> list[tuple[str, float]]:
        """The `k` best documents as (document id, score), best first."""
        query = self.embedder.embed(question)
        scored = [(similarity(query, vector), doc_id) for doc_id, vector in self.chunks]
        scored.sort(key=lambda pair: (-pair[0], pair[1]))
        best: dict[str, float] = {}
        for score, doc_id in scored:
            best.setdefault(doc_id, score)
        return list(best.items())[:k]
