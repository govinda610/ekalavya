import pytest

from bpe.tokenizer import Tokenizer


def make(text="aaabdaaabac", merges=3):
    t = Tokenizer()
    t.train(text, merges)
    return t


def test_encode_uses_the_merges_in_the_order_learned():
    t = make()
    assert t.encode("aaabdaaabac") == [258, ord("d"), 258, ord("a"), ord("c")]
    assert t.encode("aab") == [256, ord("b")], "aa was learned before ab"
    assert t.encode("") == []


def test_back_and_forth_in_any_language():
    t = make("नमस्ते दुनिया, hello world, नमस्ते hello", 20)
    for text in ("hello दुनिया", "🙂 never seen", "a\nb\t"):
        assert t.decode(t.encode(text)) == text


def test_strange_ids():
    t = make()
    assert t.decode([0xE0]) == "�"
    with pytest.raises(ValueError):
        t.decode([999])
