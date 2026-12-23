"""Run this file to watch one order get charged twice."""

from fakes.clock import FakeClock
from fakes.payment_api import FakePaymentAPI
from payments.agent import PaymentAgent

api = FakePaymentAPI(script=["timeout_after"])  # the first charge goes through, then times out
agent = PaymentAgent(api, FakeClock())
charge = agent.pay({"id": "order-42", "amount_cents": 1999, "card": "4242"})

print("charge returned to the agent:", charge["id"])
print("charges the customer sees:   ", [c["id"] for c in api.charges])
print("requests sent:               ", len(api.calls))
