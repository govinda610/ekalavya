import random

from bpe.tokenizer import Tokenizer
from tests.test_2_encode import make


def test_encoding_the_training_text_equals_the_trained_sequence():
    rng = random.Random(1)
    for _ in range(30):
        text = "".join(rng.choice("abc ") for _ in range(120))
        t = make(text, 15)
        ids = list(text.encode())
        for n, (a, b) in enumerate(t.merges, 256):
            out, i = [], 0
            while i < len(ids):
                hit = ids[i:i + 2] == [a, b]
                out.append(n if hit else ids[i]); i += 2 if hit else 1
            ids = out
        assert t.encode(text) == ids and t.decode(ids) == text


def test_ties_go_to_the_smaller_pair():
    t = Tokenizer()
    t.train("xyxyabab", 1)
    assert t.merges == [(ord("a"), ord("b"))]


def test_no_merging_across_a_special_token():
    t = make("abababab", 1)
    x = t.add_special("|")
    assert t.encode("a|b") == [ord("a"), x, ord("b")]


def test_special_names_with_signs_in_them():
    t = make()
    x = t.add_special("[.*]+")
    assert t.encode("a[.*]+a") == [ord("a"), x, ord("a")]


def test_training_again_starts_over():
    t = make()
    t.train("zzzz", 1)
    assert t.merges == [(ord("z"), ord("z"))]
