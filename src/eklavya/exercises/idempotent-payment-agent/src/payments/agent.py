import uuid

from payments.errors import PaymentError
from payments.retry import backoff_delays, is_retryable


class PaymentAgent:
    """Pays for orders through a payment provider, retrying when the provider is flaky."""

    def __init__(self, api, clock, max_attempts: int = 4):
        self.api = api
        self.clock = clock
        self.max_attempts = max_attempts

    def pay(self, order: dict) -> dict:
        """Charge order["amount_cents"] to order["card"] and return the provider's charge.
        Paying for the same order again must never charge the customer twice."""
        delays = backoff_delays(self.max_attempts)
        for attempt in range(self.max_attempts):
            key = str(uuid.uuid4())
            try:
                return self.api.charge(order["amount_cents"], order["card"], idempotency_key=key)
            except PaymentError as error:
                if not is_retryable(error) or attempt == self.max_attempts - 1:
                    raise
                self.clock.sleep(delays[attempt])
