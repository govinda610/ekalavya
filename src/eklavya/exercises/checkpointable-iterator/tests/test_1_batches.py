from itertools import islice

import pytest

from loader.stream import Stream


@pytest.mark.concept("Iterables, iterators, generators, yield")
def test_batches():
    s = Stream(list("abcde"), 2)
    assert iter(s) is s and list(s) == [["a", "b"], ["c", "d"], ["e"]] and list(s) == []
    assert list(Stream([1, 2], 2, epochs=2)) == [[1, 2], [1, 2]] and list(Stream([], 3)) == []


def test_each_epoch_has_its_own_order():
    data = list(range(50))
    first, second = list(Stream(data, 50, seed=1, epochs=2))
    assert sorted(first) == sorted(second) == data and first != second and first != data
    assert list(Stream(data, 50, seed=1)) == [first] and list(Stream(data, 50, seed=2)) != [first]
    assert data == list(range(50))


def test_without_end():
    assert list(islice(Stream([1, 2, 3], 2, epochs=None), 5)) == [[1, 2], [3], [1, 2], [3], [1, 2]]
