"""Change against the month before."""
from . import _topics

KIND = "sql"
TOPIC = _topics.SQL
TITLE, LEVEL, MINUTES = "Better than last month?", 3, 18
STATEMENT = """Return, for every month with sales, the total of that month and the change against the calendar month right before it. If that month had no sales,
the change is `NULL`.

Columns: `month` (as `2026-03`), `total`, `change`. Order by month."""
SCHEMA = "CREATE TABLE sales(day TEXT, amount INTEGER);"
SAMPLE = {"sales": [["2026-01-05", 100], ["2026-01-20", 50], ["2026-02-01", 120], ["2026-04-09", 80]]}
WHY = "February is 30 lower than January. March had no sales, so April has nothing to compare with."
IDEA = "`LAG` gives the row before, which here can be an older month. Join the monthly totals to themselves on `strftime('%Y-%m', month || '-01', '-1 month')` instead."
QUERY = """WITH m AS (SELECT substr(day, 1, 7) AS month, SUM(amount) AS total FROM sales GROUP BY 1)
SELECT a.month, a.total, a.total - b.total AS change
FROM m a LEFT JOIN m b ON b.month = strftime('%Y-%m', a.month || '-01', '-1 month') ORDER BY a.month"""


def edges():
    return [{"sales": []}, {"sales": [["2026-05-01", 9]]}, {"sales": [["2025-12-31", 5], ["2026-01-01", 5]]}, {"sales": [["2025-01-31", 5], ["2026-01-01", 5]]}]


def big(r):
    return [{"sales": [[f"20{r.randint(10, 26)}-{r.choice([1, 2, 3, 5, 6, 8, 9, 11, 12]):02}-{r.randint(1, 28):02}", r.randint(1, 500)] for _ in range(6000)]}]
