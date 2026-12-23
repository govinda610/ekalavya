from decoding.sample import greedy
from fakes.models import TableModel


def test_until_eos():
    m = TableModel([[0, 5, 1, 0], [0, 0, 5, 1], [0, 0, 0, 5], [0, 0, 0, 0]])
    prompt = [0]
    assert greedy(m, prompt, 10) == [1, 2, 3] and prompt == [0] and m.calls == 3


def test_max_new_and_ties():
    m = TableModel([[7, 7, 0], [0, 0, 0], [0, 0, 0]])
    assert greedy(m, [0], 4) == [0, 0, 0, 0] and greedy(m, [0], 0) == []
