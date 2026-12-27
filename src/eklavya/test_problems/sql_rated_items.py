"""Ratings with a minimum number."""
from . import _topics

KIND = "sql"
TOPIC = _topics.SQL
TITLE, LEVEL, MINUTES = "Well rated, by enough people", 1, 10
STATEMENT = """Return the items with an average rating of 4 or more from at least 3 different people. If a person rated an item several times, all these ratings count
for the average, but it is still one person.

Columns: `item`, `average` (rounded to 2 decimals), `people`. Order by average, the highest first, then by item."""
SCHEMA = "CREATE TABLE ratings(item TEXT, person INTEGER, stars INTEGER);"
SAMPLE = {"ratings": [["mug", 1, 5], ["mug", 2, 4], ["mug", 3, 4], ["pen", 1, 5], ["pen", 1, 5], ["pen", 2, 5]]}
WHY = "The pen has three ratings, but from two people."
IDEA = "Conditions on groups go into `HAVING`, and people are counted with `COUNT(DISTINCT person)`."
QUERY = """SELECT item, ROUND(AVG(stars), 2) AS average, COUNT(DISTINCT person) AS people FROM ratings
GROUP BY item HAVING AVG(stars) >= 4 AND COUNT(DISTINCT person) >= 3 ORDER BY average DESC, item"""


def edges():
    return [{"ratings": []}, {"ratings": [["a", i, 4] for i in range(3)] + [["b", i, 4] for i in range(3)]}, {"ratings": [["a", 1, 4], ["a", 2, 4], ["a", 3, 3]]}]


def big(r):
    return [{"ratings": [[f"i{r.randint(1, 300):03}", r.randint(1, 50), r.choice([2, 4, 5, 5])] for _ in range(4000)]}]
