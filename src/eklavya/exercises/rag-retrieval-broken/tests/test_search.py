import pytest

from fakes.embedder import WordCountEmbedder
from retrieval.index import Index


def make(docs, size=8, overlap=3):
    index = Index(WordCountEmbedder(), size, overlap)
    for doc_id, text in docs.items():
        index.add(doc_id, text)
    return index


def test_finds_the_document_that_matches():
    index = make({"pay": "how to pay an invoice", "login": "reset your password"})
    assert index.search("reset password", k=1)[0][0] == "login"


@pytest.mark.concept("Chunking strategies and overlap for retrieval")
def test_a_phrase_across_a_chunk_boundary_is_still_found():
    index = make({"guide": "open the settings page then choose export data to csv from the menu"}, size=8, overlap=3)
    score = index.search("export data to", k=1)[0][1]
    assert score > 0.6, f"the phrase was cut in half, so its best chunk only scores {score:.2f}"


@pytest.mark.concept("Embedding similarity: cosine vs dot product and normalization")
def test_a_long_page_does_not_win_just_by_being_long():
    index = make({"refunds": "refund rules for customers",
                  "policy": "refund account terms account refund terms account refund terms account terms refund"},
                 size=50, overlap=5)
    assert index.search("refund rules", k=1)[0][0] == "refunds", "the long policy page won"


def test_k_different_documents_come_back():
    index = make({"a": "tax " * 30, "b": "tax form", "c": "tax office hours"}, size=8, overlap=3)
    found = [doc_id for doc_id, _ in index.search("tax", k=3)]
    assert sorted(found) == ["a", "b", "c"], f"asked for 3 sources, got {found}"
