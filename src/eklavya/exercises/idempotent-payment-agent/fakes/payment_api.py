from payments.errors import CardDeclined, PaymentTimeout, ServerError


class FakePaymentAPI:
    """An in-memory payment provider whose failures are scripted by the test.

    `script` has one step per call, used in order; once it runs out every call succeeds.
      "ok"              charge the card and answer
      "timeout_after"   charge the card, then time out (money moved, the caller can't tell)
      "timeout_before"  time out without charging
      "server_error"    fail with a 5xx; nothing is charged
      "declined"        refuse the card

    Like real providers it honours idempotency keys: a request whose key was seen before
    returns the original charge and charges nothing new.
    """

    def __init__(self, script=()):
        self.script = list(script)
        self.calls: list[str] = []      # the idempotency key of every request, in order
        self.charges: list[dict] = []   # every charge that actually moved money
        self._by_key: dict[str, dict] = {}

    def charge(self, amount_cents: int, card: str, idempotency_key: str) -> dict:
        self.calls.append(idempotency_key)
        step = self.script.pop(0) if self.script else "ok"
        if step == "declined":
            raise CardDeclined(f"card {card} was declined")
        if step == "server_error":
            raise ServerError("503 from the payment provider")
        if step == "timeout_before":
            raise PaymentTimeout("no answer from the payment provider")
        charge = self._by_key.get(idempotency_key)
        if charge is None:
            charge = {"id": f"ch_{len(self.charges) + 1}", "amount_cents": amount_cents, "card": card}
            self.charges.append(charge)
            self._by_key[idempotency_key] = charge
        if step == "timeout_after":
            raise PaymentTimeout("no answer from the payment provider")
        return dict(charge)
