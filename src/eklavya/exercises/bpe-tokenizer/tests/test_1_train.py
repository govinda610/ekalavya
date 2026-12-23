import time

import pytest

from bpe.tokenizer import Tokenizer


@pytest.mark.concept("Subword tokenization: BPE, WordPiece, SentencePiece")
def test_the_textbook_example():
    t = Tokenizer()
    t.train("aaabdaaabac", 3)
    a, b = ord("a"), ord("b")
    assert t.merges == [(a, a), (a, b), (256, 257)]


def test_stops_when_nothing_repeats():
    t = Tokenizer()
    t.train("abcd", 10)
    assert t.merges == []
    t.train("", 10)
    assert t.merges == []


def test_training_is_quick_enough():
    text = "the cat sat on the mat and the dog ate the cat food " * 400
    t, start = Tokenizer(), time.perf_counter()
    t.train(text, 50)
    assert time.perf_counter() - start < 4 and len(t.merges) > 30
