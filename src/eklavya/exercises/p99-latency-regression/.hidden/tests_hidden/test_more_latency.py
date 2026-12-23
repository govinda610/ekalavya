import threading
import time

import pytest

from fakes.backend import FakeRateService, shop
from orders.api import OrdersAPI
from orders.pricing import Rates


def test_two_requests_for_the_same_missing_rate_cause_one_call():
    service = FakeRateService({"JPY": 150.0})
    service.hold("JPY")
    rates, got = Rates(service), []
    threads = [threading.Thread(target=lambda: got.append(rates.get("JPY")), daemon=True) for _ in range(4)]
    for t in threads:
        t.start()
    assert service.started.wait(2)
    time.sleep(0.05)  # give the others the chance to (wrongly) start a call of their own
    service.release.set()
    for t in threads:
        t.join(2)
    assert got == [150.0] * 4 and service.calls == ["JPY"]


def test_a_failure_reaches_the_caller_and_is_not_remembered():
    service = FakeRateService({"EUR": 0.5})
    service.failures = 1
    rates = Rates(service)
    with pytest.raises(ConnectionError):
        rates.get("EUR")
    assert rates.get("EUR") == 0.5


def test_no_orders():
    assert OrdersAPI(shop(0), Rates(FakeRateService({}))).list_orders("ada") == []
