from garage.fees import ChargingFee, DailyCap, HourlyFee
from garage.garage import Car, ElectricCar, Full, Motorbike, Van
from tests.kit import make


def test_an_electric_car_prefers_a_large_charger_to_a_medium_without():
    g, _ = make("medium", "large+")
    assert g.enter(ElectricCar("E")).spot == "l1"


def test_a_van_does_not_fit_a_medium_spot():
    g, _ = make("medium", "medium")
    try:
        g.enter(Van("V"))
    except Full:
        assert g.free("medium") == 2
    else:
        raise AssertionError("a van was put on a medium spot")


def test_the_same_car_twice_at_the_same_time_of_day():
    g, clock = make("medium")
    first = g.enter(Car("A")); clock.now = 30; g.leave(first)
    second = g.enter(Car("A")); clock.now = 100
    assert g.leave(second) == 600


def test_fees_can_be_nested_either_way():
    assert DailyCap(ChargingFee(HourlyFee(100), 50), 500).price(300, True) == 500
    assert ChargingFee(DailyCap(HourlyFee(100), 200), 50).price(300, True) == 450
    assert ChargingFee(HourlyFee(100), 50).price(300, False) == 500


def test_a_cap_with_free_minutes():
    fee = DailyCap(HourlyFee(100, free_minutes=10), 1000)
    assert fee.price(5) == 0 and fee.price(1440 + 5) == 1000


def test_a_bike_uses_a_normal_spot_before_a_charger():
    g, _ = make("small+", "large")
    assert g.enter(Motorbike("B")).spot == "l1"
