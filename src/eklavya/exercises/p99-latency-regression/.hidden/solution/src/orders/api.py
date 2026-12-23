class OrdersAPI:
    def __init__(self, db, rates):
        self.db = db
        self.rates = rates

    def list_orders(self, customer: str, currency: str = "USD") -> list[dict]:
        """One row per order, newest first: id, product names, and the total in `currency`."""
        orders = self.db.orders_of(customer)
        page = []
        items_of: dict[str, list[dict]] = {o["id"]: [] for o in orders}
        for item in self.db.items_of_orders(list(items_of)):
            items_of[item["order_id"]].append(item)
        names = self.db.product_names({i["product_id"] for items in items_of.values() for i in items})
        rate = 1.0 if currency == "USD" else self.rates.get(currency)
        for order in orders:
            items = items_of[order["id"]]
            page.append({"id": order["id"], "products": [names[i["product_id"]] for i in items],
                         "total": round(sum(i["usd"] for i in items) * rate, 2)})
        return page
