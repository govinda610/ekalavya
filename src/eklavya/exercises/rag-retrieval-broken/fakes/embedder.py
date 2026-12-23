from collections import Counter


class WordCountEmbedder:
    """A stand-in for an embedding model: one dimension per word, its value is the word's count."""

    def embed(self, text: str) -> dict[str, float]:
        return dict(Counter(text.lower().split()))
