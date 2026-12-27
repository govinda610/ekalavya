"""Sizes of connected areas."""
from ._topics import GRAPHS

TITLE, LEVEL, TOPIC, MINUTES = "Rooms by size", 3, GRAPHS, 20
STATEMENT = """A floor plan has `.` for floor and `#` for wall. Floor tiles that touch at a side belong to the same room. Return the sizes of all
rooms, the largest first."""
PARAMS, RETURNS = [("plan", "str[]")], "int[]"
LIMITS = ["1 to 400 rows, all of the same length of 1 to 400", "without any floor the answer is an empty list"]
SAMPLES = [[["..#", "##.", "..#"]]]
WHY = "The two tiles at the top, the two at the bottom, and the one on the right. Tiles that touch only at a corner are not connected."
IDEA = "Flood fill from every tile not seen yet. Use your own stack or queue: a recursive version runs out of depth when one room has 100 000 tiles."


def solve(plan):
    rows, cols, seen, sizes = len(plan), len(plan[0]), set(), []
    for r in range(rows):
        for c in range(cols):
            if plan[r][c] == "#" or (r, c) in seen:
                continue
            stack, size = [(r, c)], 0
            seen.add((r, c))
            while stack:
                y, x = stack.pop()
                size += 1
                for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                    if 0 <= ny < rows and 0 <= nx < cols and plan[ny][nx] == "." and (ny, nx) not in seen:
                        seen.add((ny, nx))
                        stack.append((ny, nx))
            sizes.append(size)
    return sorted(sizes, reverse=True)


def edges():
    return [[["#"]], [["."]], [["#.", ".#"]], [["...", ".#.", "..."]], [[".#.#."]]]


def small(r):
    return [["".join(r.choice("..#") for _ in range(6)) for _ in range(5)]]


def big(r):
    return [[["." * 400] * 400], [["".join(r.choice("...##") for _ in range(400)) for _ in range(400)]]]
