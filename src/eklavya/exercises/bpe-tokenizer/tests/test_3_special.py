from tests.test_2_encode import make


def test_special_tokens():
    t = make()
    end = t.add_special("<|end|>")
    assert end == 259 and t.add_special("<|end|>") == 259
    assert t.encode("aa<|end|>b") == [256, 259, ord("b")] and t.decode([256, 259]) == "aa<|end|>"


def test_the_longest_wins():
    t = make()
    short, long = t.add_special("<a>"), t.add_special("<a><b>")
    assert t.encode("<a><b><a>") == [long, short]
