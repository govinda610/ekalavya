"""Seat groups in a row."""
from ._topics import ARRAYS

TITLE, LEVEL, TOPIC, MINUTES = "Seats together", 2, ARRAYS, 14
STATEMENT = """A cinema row is a text of `.` (free) and `#` (taken). Groups come one after another. A group of `g` people takes the first
place, from the left, where `g` free seats are next to each other, and sits at the left end of it. If there is no such place, the
group goes home. Return the row after all groups have come."""
PARAMS, RETURNS = [("row", "str"), ("groups", "int[]")], "str"
LIMITS = ["1 to 2000 seats", "0 to 500 groups of 1 to 50 people"]
SAMPLES = [["..#...#.", [3, 1, 2, 1]]]
WHY = "Three sit at 3 to 5, one at 0, the group of two finds no place, and one more sits at 1. Only seat 7 stays free."
IDEA = "`row.find('.' * g)` finds the place. Then build the new row from what is before, the group, and what is after."


def solve(row, groups):
    for g in groups:
        at = row.find("." * g)
        if at >= 0:
            row = row[:at] + "#" * g + row[at + g:]
    return row


def edges():
    return [[".", [1]], ["#", [1]], ["...", []], ["....", [5, 4]], [".#.#.", [1, 1, 1, 1]], ["..", [1, 2, 1]]]


def small(r):
    return ["".join(r.choice("...#") for _ in range(14)), [r.randint(1, 4) for _ in range(6)]]


def big(r):
    return [["".join(r.choice(".......#") for _ in range(2000)), [r.randint(1, 12) for _ in range(500)]]]
