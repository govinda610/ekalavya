from decoding.sample import generate
from fakes.models import FixedRandom, TableModel


def test_draws_by_cumulative_probability():
    m = TableModel([[0, 0, 0, 0]] * 4)                  # every token has 0.25
    assert generate(m, [0], 3, FixedRandom(0.0, 0.3, 0.74)) == [0, 1, 2]
    assert generate(m, [0], 9, FixedRandom(0.6, 0.99)) == [2, 3]


def test_repetition_penalty():
    m = TableModel([[4.0, 3.0, -9], [4.0, 3.0, -9], [0, 0, 0]])
    assert generate(m, [0], 1, FixedRandom(0.5), temperature=0, repetition_penalty=2) == [1]
    m = TableModel([[-1.0, -1.5, -9], [0, 0, 0], [0, 0, 0]])
    assert generate(m, [0], 1, FixedRandom(0.5), temperature=0, repetition_penalty=2) == [1]
