"""Customers without an order."""
from . import _topics

KIND = "sql"
TOPIC = _topics.SQL
TITLE, LEVEL, MINUTES = "Signed up, never bought", 1, 10
STATEMENT = """Return the customers who have no paid order. An order counts as paid when its `status` is `'paid'`; other orders do not count. Some orders have
no customer (`customer_id` is `NULL`).

Columns: `id`, `name`. Order by id."""
SCHEMA = "CREATE TABLE customers(id INTEGER, name TEXT);\nCREATE TABLE orders(id INTEGER, customer_id INTEGER, status TEXT);"
SAMPLE = {"customers": [[1, "Ada"], [2, "Bo"], [3, "Cy"]], "orders": [[10, 1, "paid"], [11, 2, "cancelled"], [12, None, "paid"]]}
WHY = "Bo has only a cancelled order and Cy has none."
IDEA = "`NOT IN` over a list with a NULL in it is never true, so it returns nothing. Use `NOT EXISTS`, or a `LEFT JOIN` with `status = 'paid'` in the `ON` part, not in `WHERE`."
QUERY = """SELECT id, name FROM customers c
WHERE NOT EXISTS (SELECT 1 FROM orders o WHERE o.customer_id = c.id AND o.status = 'paid') ORDER BY id"""


def edges():
    return [{"customers": [[1, "A"]], "orders": []}, {"customers": [], "orders": [[1, 1, "paid"]]},
            {"customers": [[2, "B"], [1, "A"]], "orders": [[1, 1, "paid"], [2, 1, "cancelled"], [3, None, "cancelled"]]}]


def big(r):
    return [{"customers": [[i, f"c{i}"] for i in range(1500)],
             "orders": [[i, r.choice([None, r.randrange(1500)]), r.choice(["paid", "cancelled", "open"])] for i in range(1500)]}]
