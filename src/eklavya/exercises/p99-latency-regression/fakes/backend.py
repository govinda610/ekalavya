import threading

CALL_MS = 5


class FakeDB:
    """Orders, their items and product names. `ms` is the database time used so far."""

    def __init__(self, orders: dict[str, list[dict]], items: list[dict], products: dict[str, str]):
        self._orders, self._items, self._products = orders, items, products
        self.calls = 0

    @property
    def ms(self) -> int:
        return self.calls * CALL_MS

    def orders_of(self, customer: str) -> list[dict]:
        self.calls += 1
        return list(self._orders.get(customer, []))

    def items_of_orders(self, order_ids: list[str]) -> list[dict]:
        """Every item of these orders, in one query."""
        self.calls += 1
        wanted = set(order_ids)
        return [i for i in self._items if i["order_id"] in wanted]

    def product_names(self, product_ids: set[str]) -> dict[str, str]:
        """Names by product id, in one query."""
        self.calls += 1
        return {p: self._products[p] for p in product_ids}


class FakeRateService:
    """fetch() answers at once, unless hold(currency) was called: then it signals `started` and
    waits for `release`."""

    def __init__(self, rates: dict[str, float]):
        self._rates = rates
        self.calls: list[str] = []
        self.failures = 0
        self._held: set[str] = set()
        self.started, self.release = threading.Event(), threading.Event()

    def hold(self, currency: str) -> None:
        self._held.add(currency)

    def fetch(self, currency: str) -> float:
        self.calls.append(currency)
        if currency in self._held:
            self.started.set()
            self.release.wait(timeout=5)
        if self.failures:
            self.failures -= 1
            raise ConnectionError("rate service is down")
        return self._rates[currency]


def shop(n_orders: int) -> FakeDB:
    orders = {"ada": [{"id": f"o{i}"} for i in range(n_orders)]}
    items = [{"order_id": f"o{i}", "product_id": f"p{(i + j) % 3}", "usd": 10.0 + j} for i in range(n_orders) for j in range(2)]
    return FakeDB(orders, items, {"p0": "pen", "p1": "ink", "p2": "pad"})
