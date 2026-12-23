import threading

import pytest

from fakes.backend import FakeRateService, shop
from orders.api import OrdersAPI
from orders.pricing import Rates


def test_the_page_is_right():
    api = OrdersAPI(shop(2), Rates(FakeRateService({"EUR": 0.5})))
    assert api.list_orders("ada", "EUR") == [
        {"id": "o0", "products": ["pen", "ink"], "total": 10.5},
        {"id": "o1", "products": ["ink", "pad"], "total": 10.5}]


@pytest.mark.concept("Databases: SQL deep dive, indexing, transactions, PostgreSQL")
def test_more_orders_do_not_mean_more_queries():
    small, big = shop(2), shop(50)
    for db in (small, big):
        OrdersAPI(db, Rates(FakeRateService({}))).list_orders("ada")
    assert big.calls == small.calls, f"2 orders took {small.calls} queries, 50 took {big.calls}"


def test_fifty_orders_fit_the_time_budget():
    db = shop(50)
    OrdersAPI(db, Rates(FakeRateService({}))).list_orders("ada")
    assert db.ms <= 20, f"the page used {db.ms} ms of database time"


def test_a_rate_is_fetched_once():
    service = FakeRateService({"EUR": 0.5})
    api = OrdersAPI(shop(3), Rates(service))
    api.list_orders("ada", "EUR"); api.list_orders("ada", "EUR")
    assert service.calls == ["EUR"]


@pytest.mark.concept("Observability and distributed tracing: OpenTelemetry, LangSmith, p95 latency")
def test_a_slow_currency_does_not_block_a_cached_one():
    service = FakeRateService({"EUR": 0.5, "JPY": 150.0})
    rates = Rates(service)
    rates.get("EUR")
    service.hold("JPY")
    slow = threading.Thread(target=rates.get, args=("JPY",), daemon=True)
    slow.start()
    assert service.started.wait(2)
    got = []
    quick = threading.Thread(target=lambda: got.append(rates.get("EUR")), daemon=True)
    quick.start(); quick.join(timeout=1)
    service.release.set(); slow.join(2)
    assert got == [0.5], "a request for EUR had to wait for the slow JPY call"
