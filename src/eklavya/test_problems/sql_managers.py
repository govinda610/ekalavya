"""People who earn more than their manager."""
from . import _topics

KIND = "sql"
TOPIC = _topics.SQL
TITLE, LEVEL, MINUTES = "Above the boss", 2, 14
STATEMENT = """Return every manager who has at least one direct report with a higher salary than their own, and how many such reports there are.

Columns: `manager`, `reports`. Order by reports, the most first, then by manager."""
SCHEMA = "CREATE TABLE people(id INTEGER, name TEXT, salary INTEGER, manager_id INTEGER);"
SAMPLE = {"people": [[1, "Ada", 100, None], [2, "Bo", 120, 1], [3, "Cy", 90, 1], [4, "Dee", 130, 2]]}
WHY = "Bo earns more than Ada, and Dee more than Bo."
IDEA = "Join the table to itself: one copy for the person, one for their manager. Group by the manager's id, since two managers can have the same name."
QUERY = """SELECT m.name AS manager, COUNT(*) AS reports FROM people p JOIN people m ON p.manager_id = m.id
WHERE p.salary > m.salary GROUP BY m.id, m.name ORDER BY reports DESC, manager"""


def edges():
    return [{"people": []}, {"people": [[1, "A", 5, None], [2, "B", 5, 1]]}, {"people": [[1, "Sam", 5, None], [2, "Sam", 5, None], [3, "C", 9, 1], [4, "D", 9, 2]]},
            {"people": [[1, "A", 5, 99], [2, "B", 6, 1], [3, "C", 7, 1]]}]


def big(r):
    return [{"people": [[i, f"n{i}", r.randint(1, 100), r.randrange(50) if i >= 50 else None] for i in range(4000)]}]
