import pytest

from rooms.plan import busiest, plan


def test_enough_rooms():
    assert plan(3, [(0, 5), (1, 2), (3, 4)]) == [(0, 0, 5), (1, 1, 2), (1, 3, 4)]


@pytest.mark.concept("DS&A: trees, BSTs, heaps")
def test_waiting_keeps_the_length():
    assert plan(2, [(0, 10), (1, 5), (2, 7), (3, 4)]) == [(0, 0, 10), (1, 1, 5), (1, 5, 10), (0, 10, 11)]
    assert busiest(2, [(0, 10), (1, 5), (2, 7), (3, 4)]) == 0


def test_any_order_in_and_the_same_order_out():
    assert plan(1, [(5, 6), (0, 3)]) == [(0, 5, 6), (0, 0, 3)]


def test_no_meetings():
    assert plan(2, []) == [] and busiest(2, []) == 0
