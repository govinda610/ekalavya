import pytest

from garage.fees import ChargingFee, HourlyFee
from garage.garage import Car, ElectricCar
from tests.kit import make


@pytest.mark.concept("Python OOP: dunder methods, property, dataclasses, ABCs, MRO, composition vs inheritance")
def test_chargers_are_for_electric_cars_first():
    g, _ = make("medium+", "medium", "large", "large+")
    assert g.enter(Car("A")).spot == "m1" and g.enter(Car("B")).spot == "l2"
    assert g.enter(ElectricCar("E")).spot == "m0" and g.enter(Car("C")).spot == "l3"


def test_electric_pays_like_a_car_and_for_the_charger():
    fees = {Car: HourlyFee(300), ElectricCar: ChargingFee(HourlyFee(300), 100)}
    g, clock = make("medium+", "medium", fees=fees)
    on, off = g.enter(ElectricCar("E")), g.enter(ElectricCar("F"))
    clock.now = 90
    assert g.leave(on) == 800 and g.leave(off) == 600
    g, clock = make("medium+")
    ticket = g.enter(ElectricCar("E")); clock.now = 10
    assert g.leave(ticket) == 300, "without a fee of its own it pays the car's fee"
