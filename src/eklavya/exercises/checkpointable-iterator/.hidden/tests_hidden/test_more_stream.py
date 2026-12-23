import pytest

from loader.stream import Stream


def test_restore_goes_backwards_and_after_the_end():
    s = Stream(list(range(7)), 2, seed=1, epochs=2)
    start = s.state()
    everything = list(s)
    end = s.state()
    s.restore(start)
    assert list(s) == everything
    s.restore(end)
    assert list(s) == []


def test_a_refused_state_changes_nothing():
    s = Stream([1, 2, 3], 1)
    next(s)
    with pytest.raises(ValueError):
        s.restore(Stream([1, 2], 1).state())
    assert next(s) == [2]


def test_a_machine_continues_by_itself():
    make = lambda: Stream(list(range(20)), 3, seed=2, epochs=2).split(1, 2)
    s = make()
    everything = list(make())
    next(s); next(s)
    again = make()
    again.restore(s.state())
    assert list(again) == everything[2:]
    with pytest.raises(ValueError):
        Stream(list(range(20)), 3, seed=2, epochs=2).restore(s.state())


def test_more_machines_than_batches():
    assert list(Stream([1, 2], 1, epochs=2).split(2, 3)) == [] and list(Stream([1, 2], 1, epochs=2).split(1, 3)) == [[2], [2]]


def test_split_with_a_bad_rank():
    for rank, world in ((3, 3), (-1, 2)):
        with pytest.raises(ValueError):
            Stream([1], 1).split(rank, world)
