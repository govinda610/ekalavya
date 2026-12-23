import pytest

from fakes.embedder import WordCountEmbedder
from retrieval.chunker import chunk_words
from retrieval.index import Index, similarity


@pytest.mark.concept("Chunking strategies and overlap for retrieval")
def test_every_phrase_up_to_the_overlap_is_whole_somewhere():
    words = [f"w{i}" for i in range(23)]
    chunks = chunk_words(" ".join(words), size=7, overlap=4)
    for i in range(len(words) - 3):
        phrase = " ".join(words[i:i + 4])
        assert any(phrase in c for c in chunks), phrase
    assert all(len(c.split()) <= 7 for c in chunks)


@pytest.mark.concept("Embedding similarity: cosine vs dot product and normalization")
def test_repeating_a_text_does_not_change_its_similarity():
    embed = WordCountEmbedder().embed
    assert similarity(embed("late fee"), embed("late fee")) == pytest.approx(1.0)
    assert similarity(embed("late fee"), embed("late fee " * 9)) == pytest.approx(1.0)


def test_best_chunk_decides_and_order_is_best_first():
    index = Index(WordCountEmbedder(), size=3, overlap=1)
    index.add("mixed", "nothing here at all export data")
    index.add("half", "export nothing")
    index.add("none", "unrelated words")
    result = index.search("export data", k=5)
    assert [d for d, _ in result] == ["mixed", "half", "none"]
    assert [s for _, s in result] == sorted((s for _, s in result), reverse=True)


def test_empty_text_scores_zero():
    assert similarity({}, {"a": 1}) == 0.0 and similarity({"a": 1}, {}) == 0.0
