import pytest

from fakes.clock import FakeClock
from fakes.payment_api import FakePaymentAPI
from payments.agent import PaymentAgent
from payments.errors import CardDeclined


def make_agent(script=()):
    api = FakePaymentAPI(script)
    clock = FakeClock()
    return PaymentAgent(api, clock), api, clock


def test_retry_returns_the_original_charge():
    agent, api, _ = make_agent(["timeout_after"])
    charge = agent.pay({"id": "o-7", "amount_cents": 500, "card": "1111"})
    assert charge["id"] == api.charges[0]["id"]


def test_timeout_before_the_charge_then_success_charges_once():
    agent, api, _ = make_agent(["timeout_before", "timeout_before"])
    agent.pay({"id": "o-8", "amount_cents": 500, "card": "1111"})
    assert len(api.charges) == 1


def test_different_orders_are_both_charged():
    agent, api, _ = make_agent()
    agent.pay({"id": "o-1", "amount_cents": 100, "card": "1111"})
    agent.pay({"id": "o-2", "amount_cents": 100, "card": "1111"})
    assert len(api.charges) == 2


def test_declined_card_does_not_wait():
    agent, _, clock = make_agent(["declined"])
    with pytest.raises(CardDeclined):
        agent.pay({"id": "o-9", "amount_cents": 100, "card": "0000"})
    assert clock.sleeps == []
