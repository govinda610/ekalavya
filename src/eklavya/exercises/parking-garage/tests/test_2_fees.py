import pytest

from garage.fees import DailyCap, HourlyFee


@pytest.mark.parametrize("minutes, cents", [(0, 0), (1, 200), (60, 200), (61, 400)])
def test_hourly(minutes, cents):
    assert HourlyFee(200).price(minutes) == cents


def test_free_minutes():
    fee = HourlyFee(200, free_minutes=15)
    assert (fee.price(15), fee.price(16)) == (0, 200)


def test_daily_cap():
    fee = DailyCap(HourlyFee(200), 1000)
    assert [fee.price(m) for m in (120, 600, 1440, 1441, 1440 + 600)] == [400, 1000, 1000, 1200, 2000]
