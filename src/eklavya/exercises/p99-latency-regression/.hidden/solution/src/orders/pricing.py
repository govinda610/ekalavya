import threading


class Rates:
    """Exchange rates from US dollars, fetched once per currency. Shared by all request threads."""

    def __init__(self, service):
        self.service = service
        self._lock = threading.Lock()
        self._rates: dict[str, float] = {}
        self._fetching: dict[str, threading.Lock] = {}

    def get(self, currency: str) -> float:
        with self._lock:
            if currency in self._rates:
                return self._rates[currency]
            fetching = self._fetching.setdefault(currency, threading.Lock())
        with fetching:  # only requests for this same missing currency wait here
            with self._lock:
                if currency in self._rates:
                    return self._rates[currency]
            rate = self.service.fetch(currency)
            with self._lock:
                self._rates[currency] = rate
            return rate
