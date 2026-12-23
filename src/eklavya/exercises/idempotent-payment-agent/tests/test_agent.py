import pytest

from fakes.clock import FakeClock
from fakes.payment_api import FakePaymentAPI
from payments.agent import PaymentAgent
from payments.errors import CardDeclined, ServerError

ORDER = {"id": "order-1", "amount_cents": 1999, "card": "4242"}


def make_agent(script=()):
    api = FakePaymentAPI(script)
    clock = FakeClock()
    return PaymentAgent(api, clock), api, clock


def test_pays_once_when_everything_works():
    agent, api, _ = make_agent()
    charge = agent.pay(ORDER)
    assert charge["amount_cents"] == 1999
    assert len(api.charges) == 1


def test_server_error_is_retried_then_succeeds():
    agent, api, clock = make_agent(["server_error"])
    agent.pay(ORDER)
    assert len(api.charges) == 1
    assert clock.sleeps == [0.5]


def test_gives_up_after_max_attempts():
    agent, api, clock = make_agent(["server_error"] * 4)
    with pytest.raises(ServerError):
        agent.pay(ORDER)
    assert len(api.calls) == 4
    assert clock.sleeps == [0.5, 1.0, 2.0]


def test_timeout_after_the_charge_does_not_charge_twice():
    agent, api, _ = make_agent(["timeout_after"])
    agent.pay(ORDER)
    assert len(api.charges) == 1, f"the customer was charged {len(api.charges)} times"


def test_paying_the_same_order_twice_charges_once():
    agent, api, _ = make_agent()
    agent.pay(ORDER)
    agent.pay(ORDER)  # e.g. the user double-clicked "Pay"
    assert len(api.charges) == 1, f"the customer was charged {len(api.charges)} times"


def test_declined_card_is_not_retried():
    agent, api, clock = make_agent(["declined"])
    with pytest.raises(CardDeclined):
        agent.pay(ORDER)
    assert len(api.calls) == 1
