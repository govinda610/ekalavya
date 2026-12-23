import threading


class Rates:
    """Exchange rates from US dollars, fetched once per currency. Shared by all request threads."""

    def __init__(self, service):
        self.service = service
        self._lock = threading.Lock()
        self._rates: dict[str, float] = {}

    def get(self, currency: str) -> float:
        with self._lock:
            if currency not in self._rates:
                self._rates[currency] = self.service.fetch(currency)
            return self._rates[currency]
