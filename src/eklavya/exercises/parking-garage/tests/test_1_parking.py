import pytest

from garage.garage import Car, Full, Motorbike, Van
from tests.kit import make


def test_the_smallest_spot_that_fits():
    g, _ = make("large", "medium", "small", "medium")
    assert g.enter(Car("A")).spot == "m1" and g.enter(Motorbike("B")).spot == "s2"
    assert g.enter(Motorbike("C")).spot == "m3" and g.enter(Car("D")).spot == "l0"
    with pytest.raises(Full):
        g.enter(Motorbike("E"))


def test_leaving_frees_the_spot():
    g, clock = make("medium")
    ticket = g.enter(Car("A"))
    assert ticket.plate == "A" and ticket.entered == 0 and g.free("medium") == 0
    clock.now = 61
    assert g.leave(ticket) == 600 and g.free("medium") == 1 and g.free("large") == 0
    with pytest.raises(ValueError):
        g.leave(ticket)


def test_a_plate_can_be_inside_once():
    g, _ = make("large", "large")
    g.enter(Van("A"))
    with pytest.raises(ValueError):
        g.enter(Car("A"))
