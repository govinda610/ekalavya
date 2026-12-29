"""Bug: state shared between calls and rows."""
from ._topics import CORE

TITLE, LEVEL, TOPIC, MINUTES = "Repair: the seating plan", 2, CORE, 12
STATEMENT = """The function should return a plan of `rows` x `cols` zeros in which every booking `[row, col]` adds 1 to its seat. Bookings outside the
plan are ignored. It puts numbers in seats nobody booked, and sometimes it fails. Repair it."""
PARAMS, RETURNS = [("rows", "int"), ("cols", "int"), ("bookings", "int[][]")], "int[][]"
LIMITS = ["`rows` and `cols` are from 1 to 300", "1 to 50 000 bookings; positions are from -5 to 400"]
SAMPLES = [[2, 3, [[0, 1], [1, 2], [0, 1], [5, 0]]]]
WHY = "Seat (0, 1) was booked twice, and row 5 does not exist."
IDEA = "In Python, Java and JavaScript one row was put in `rows` times (`[[0] * cols] * rows`, `Arrays.fill`, `Array(rows).fill`), so a booking shows up in all of them: make a new row each time. In C++ a seat’s place in the one long list is `row * cols + col`. And test both limits of row and column: a negative position is outside too."
BROKEN = """
def solution(rows: int, cols: int, bookings: list[list[int]]) -> list[list[int]]:
    plan = [[0] * cols] * rows
    for r, c in bookings:
        if r <= rows and c <= cols:
            plan[r][c] += 1
    return plan
"""


def solve(rows, cols, bookings):
    plan = [[0] * cols for _ in range(rows)]
    for r, c in bookings:
        if 0 <= r < rows and 0 <= c < cols:
            plan[r][c] += 1
    return plan


def edges():
    return [[1, 1, [[0, 0]]], [2, 2, [[2, 0], [0, 2]]], [2, 2, [[-1, 0], [0, -1]]], [3, 1, [[1, 0], [1, 0]]]]


def small(r):
    return [r.randint(1, 4), r.randint(1, 4), [[r.randint(-1, 4), r.randint(-1, 4)] for _ in range(6)]]


def big(r):
    return [[300, 300, [[r.randint(-5, 400), r.randint(-5, 400)] for _ in range(50_000)]]]
