"""Boxes fall down a grid with shelves."""
from ._topics import ARRAYS

TITLE, LEVEL, TOPIC, MINUTES = "Falling boxes", 3, ARRAYS, 20
STATEMENT = """A store room is drawn row by row, the top row first: `o` is a box, `#` is a shelf, `.` is empty. All boxes fall straight down
until they lie on the floor, on a shelf or on another box. Shelves do not move. Return the drawing afterwards."""
PARAMS, RETURNS = [("room", "str[]")], "str[]"
LIMITS = ["1 to 1000 rows, all of the same length of 1 to 1000"]
SAMPLES = [[["o.o", "o#.", "...", "#.o"]]]
WHY = "In the left column the two boxes fall onto the shelf in the last row. In the right column one box lands on the other."
IDEA = "Each column is on its own. Go from the bottom up and remember the lowest empty place; a shelf sets it to the row above the shelf."


def solve(room):
    rows, cols = len(room), len(room[0])
    out = [["#" if c == "#" else "." for c in row] for row in room]
    for c in range(cols):
        free = rows - 1
        for r in range(rows - 1, -1, -1):
            if room[r][c] == "#":
                free = r - 1
            elif room[r][c] == "o":
                out[free][c] = "o"
                free -= 1
    return ["".join(row) for row in out]


def slow(room):
    room, moved = [list(row) for row in room], True
    while moved:
        moved = False
        for r in range(len(room) - 1):
            for c in range(len(room[0])):
                if room[r][c] == "o" and room[r + 1][c] == ".":
                    room[r][c], room[r + 1][c], moved = ".", "o", True
                    break
    return ["".join(row) for row in room]


def edges():
    return [[["o"]], [["."]], [["o", "."]], [["o", "#", "."]], [["o", "o", "."]], [["ooo", "#.#", "..."]]]


def small(r):
    return [["".join(r.choice("oo#...") for _ in range(5)) for _ in range(6)]]


def big(r):
    return [[["".join(r.choice("ooo......#" if r.random() < .1 else "oo...") for _ in range(1000)) for _ in range(1000)]]]
