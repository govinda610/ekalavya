import pytest

from retrieval.chunker import chunk_words


@pytest.mark.concept("Chunking strategies and overlap for retrieval")
def test_neighbours_share_the_overlap():
    assert chunk_words("a b c d e f g", size=4, overlap=2) == ["a b c d", "c d e f", "e f g"]


def test_short_text_is_one_chunk():
    assert chunk_words("a b c", size=4, overlap=2) == ["a b c"]


def test_overlap_must_be_smaller_than_the_chunk():
    with pytest.raises(ValueError):
        chunk_words("a b", size=2, overlap=2)
