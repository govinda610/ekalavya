"""Running total per account."""
from . import _topics

KIND = "sql"
TOPIC = _topics.SQL
TITLE, LEVEL, MINUTES = "The balance after each day", 2, 14
STATEMENT = """Return the balance of every account at the end of each day on which it had a payment: the sum of all its amounts up to and including that day.
Several payments on one day give one row.

Columns: `account`, `day`, `balance`. Order by account, then day."""
SCHEMA = "CREATE TABLE payments(account TEXT, day TEXT, amount INTEGER);"
SAMPLE = {"payments": [["A", "2026-01-01", 10], ["A", "2026-01-01", 5], ["A", "2026-01-03", -4], ["B", "2026-01-02", 7]]}
WHY = "A has 15 after the first day and 11 after the third."
IDEA = "First one row per account and day with `GROUP BY`, then `SUM(...) OVER (PARTITION BY account ORDER BY day)` over those rows."
QUERY = """SELECT account, day, SUM(total) OVER (PARTITION BY account ORDER BY day) AS balance
FROM (SELECT account, day, SUM(amount) AS total FROM payments GROUP BY account, day) ORDER BY account, day"""


def edges():
    return [{"payments": []}, {"payments": [["A", "2026-01-02", 1], ["A", "2026-01-01", 1]]},
            {"payments": [["B", "2026-01-01", 3], ["A", "2026-01-01", 5], ["B", "2026-01-01", -3]]}]


def big(r):
    return [{"payments": [[f"acc{r.randint(1, 30):02}", f"2026-{r.randint(1, 12):02}-{r.randint(1, 28):02}", r.randint(-50, 90)] for _ in range(6000)]}]
