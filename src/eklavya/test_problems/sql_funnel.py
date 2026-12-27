"""A sign-up funnel."""
from . import _topics

KIND = "sql"
TOPIC = _topics.SQL
TITLE, LEVEL, MINUTES = "Where do people stop?", 3, 18
STATEMENT = """`events` holds what visitors did: `'visit'`, `'signup'` or `'pay'`, with a time. For every country count the visitors who visited, those who signed up
at some time after their first visit, and those who paid at some time after their first such sign-up.

Columns: `country`, `visited`, `signed_up`, `paid`. Order by country. Every visitor in `visitors` has a country; a country where nobody visited shows
zeros."""
SCHEMA = "CREATE TABLE visitors(id INTEGER, country TEXT);\nCREATE TABLE events(visitor_id INTEGER, what TEXT, at INTEGER);"
SAMPLE = {"visitors": [[1, "IN"], [2, "IN"], [3, "UK"]],
          "events": [[1, "visit", 1], [1, "signup", 5], [1, "pay", 9], [2, "signup", 1], [2, "visit", 2], [3, "pay", 4]]}
WHY = "Visitor 2 signed up before the first visit, so it does not count. Visitor 3 never visited."
IDEA = "Work out one row per visitor with the time of each step, each built on the one before (`MIN(at)` after the earlier time). Then `COUNT` those columns: it skips NULL, and a `LEFT JOIN` keeps the visitors without events."
QUERY = """WITH v AS (SELECT visitor_id, MIN(at) AS t FROM events WHERE what = 'visit' GROUP BY visitor_id),
s AS (SELECT e.visitor_id, MIN(e.at) AS t FROM events e JOIN v ON v.visitor_id = e.visitor_id AND e.at > v.t WHERE what = 'signup' GROUP BY e.visitor_id),
p AS (SELECT e.visitor_id, MIN(e.at) AS t FROM events e JOIN s ON s.visitor_id = e.visitor_id AND e.at > s.t WHERE what = 'pay' GROUP BY e.visitor_id)
SELECT country, COUNT(v.t) AS visited, COUNT(s.t) AS signed_up, COUNT(p.t) AS paid
FROM visitors x LEFT JOIN v ON v.visitor_id = x.id LEFT JOIN s ON s.visitor_id = x.id LEFT JOIN p ON p.visitor_id = x.id
GROUP BY country ORDER BY country"""


def edges():
    return [{"visitors": [], "events": []}, {"visitors": [[1, "A"]], "events": []},
            {"visitors": [[1, "A"]], "events": [[1, "visit", 3], [1, "signup", 3], [1, "signup", 4], [1, "pay", 4]]},
            {"visitors": [[1, "A"], [2, "B"]], "events": [[1, "visit", 1], [1, "visit", 2], [1, "signup", 2], [1, "pay", 1], [1, "pay", 8]]}]


def big(r):
    return [{"visitors": [[i, r.choice(["IN", "UK", "US", "DE"])] for i in range(1000)],
             "events": [[r.randrange(1000), r.choice(["visit", "signup", "pay"]), r.randint(1, 500)] for _ in range(5000)]}]
