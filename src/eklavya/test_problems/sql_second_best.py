"""Second highest per group."""
from . import _topics

KIND = "sql"
TOPIC = _topics.SQL
TITLE, LEVEL, MINUTES = "The second salary", 2, 15
STATEMENT = """For every department return its second highest salary: the highest one that is lower than the top salary. Departments where everybody earns the
same, or with one person, appear with `NULL`.

Columns: `department`, `salary`. Order by department."""
SCHEMA = "CREATE TABLE staff(id INTEGER, name TEXT, department TEXT, salary INTEGER);"
SAMPLE = {"staff": [[1, "Ada", "Data", 90], [2, "Bo", "Data", 90], [3, "Cy", "Data", 70], [4, "Dee", "Ops", 60]]}
WHY = "Two people earn 90 in Data, so the second salary is 70. Ops has only one salary."
IDEA = "Rank equal salaries the same: `DENSE_RANK()`. Then `MAX(CASE WHEN place = 2 THEN salary END)` per department keeps the departments that have no second salary."
QUERY = """SELECT department, MAX(CASE WHEN place = 2 THEN salary END) AS salary
FROM (SELECT department, salary, DENSE_RANK() OVER (PARTITION BY department ORDER BY salary DESC) AS place FROM staff)
GROUP BY department ORDER BY department"""


def edges():
    return [{"staff": []}, {"staff": [[1, "A", "X", 5], [2, "B", "X", 5]]}, {"staff": [[1, "A", "X", 5], [2, "B", "X", 4], [3, "C", "X", 4], [4, "D", "W", 9]]}]


def big(r):
    return [{"staff": [[i, f"p{i}", f"D{r.randint(1, 40):02}", r.randint(1, 200)] for i in range(5000)]}]
