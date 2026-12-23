class OrdersAPI:
    def __init__(self, db, rates):
        self.db = db
        self.rates = rates

    def list_orders(self, customer: str, currency: str = "USD") -> list[dict]:
        """One row per order, newest first: id, product names, and the total in `currency`."""
        orders = self.db.orders_of(customer)
        page = []
        for order in orders:
            items = self.db.items_of_orders([order["id"]])
            names = [self.db.product_names({i["product_id"]})[i["product_id"]] for i in items]
            rate = 1.0 if currency == "USD" else self.rates.get(currency)
            page.append({"id": order["id"], "products": names,
                         "total": round(sum(i["usd"] for i in items) * rate, 2)})
        return page
