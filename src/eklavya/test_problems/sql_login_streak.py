"""Longest streak of days."""
from . import _topics

KIND = "sql"
TOPIC = _topics.SQL
TITLE, LEVEL, MINUTES = "The longest streak", 4, 25
STATEMENT = """Return for every user the longest streak: the most calendar days in a row with at least one login. A user can log in several times a day.

Columns: `user`, `days`. Order by days, the longest first, then by user."""
SCHEMA = "CREATE TABLE logins(user TEXT, day TEXT);"
SAMPLE = {"logins": [["ann", "2026-02-27"], ["ann", "2026-02-28"], ["ann", "2026-02-28"], ["ann", "2026-03-01"], ["bo", "2026-01-01"], ["bo", "2026-01-03"]]}
WHY = "ann logged in on three days in a row across the end of February. bo's days are not next to each other."
IDEA = "One row per user and day. Within a streak, the day number minus the row number stays the same, so that difference names the streak: group by it, count, and take the largest."
QUERY = """WITH d AS (SELECT DISTINCT user, day FROM logins),
g AS (SELECT user, julianday(day) - ROW_NUMBER() OVER (PARTITION BY user ORDER BY day) AS streak FROM d),
n AS (SELECT user, COUNT(*) AS days FROM g GROUP BY user, streak)
SELECT user, MAX(days) AS days FROM n GROUP BY user ORDER BY days DESC, user"""


def edges():
    return [{"logins": []}, {"logins": [["a", "2026-01-01"]]}, {"logins": [["b", "2025-12-31"], ["b", "2026-01-01"], ["a", "2026-01-01"], ["a", "2026-01-02"]]},
            {"logins": [["a", "2026-01-01"], ["a", "2026-01-01"], ["a", "2026-01-01"]]}]


def big(r):
    return [{"logins": [[f"u{r.randint(1, 60):02}", f"2026-{r.randint(1, 6):02}-{r.randint(1, 28):02}"] for _ in range(6000)]}]
