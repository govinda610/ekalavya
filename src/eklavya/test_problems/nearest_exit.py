"""Steps from every place to the nearest exit."""
from ._topics import GRAPHS

TITLE, LEVEL, TOPIC, MINUTES = "The way out", 3, GRAPHS, 22
STATEMENT = """In a floor plan `E` is an exit, `#` a wall and `.` a free tile. People walk up, down, left and right. Return how many steps the
person who stands worst needs to the exit nearest to them: the largest of these distances over all free tiles. If somebody on a free
tile cannot reach any exit, return -1. If there are no free tiles, return 0."""
PARAMS, RETURNS = [("plan", "str[]")], "int"
LIMITS = ["1 to 300 rows, all of the same length of 1 to 300"]
SAMPLES = [[["E..", ".#.", "..E"]], [["E#."]]]
WHY = "In the first plan the corners top right and bottom left are two steps from an exit, and nobody is further. In the second a wall is in the way."
IDEA = "Do not search from every tile. Put all exits into one queue with distance 0 and search outwards once: each tile is then reached from its nearest exit first."


def solve(plan):
    from collections import deque
    rows, cols = len(plan), len(plan[0])
    dist = {(r, c): 0 for r in range(rows) for c in range(cols) if plan[r][c] == "E"}
    q, worst = deque(dist), 0
    while q:
        y, x = q.popleft()
        for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
            if 0 <= ny < rows and 0 <= nx < cols and plan[ny][nx] != "#" and (ny, nx) not in dist:
                dist[ny, nx] = worst = dist[y, x] + 1
                q.append((ny, nx))
    return worst if len(dist) == sum(ch != "#" for row in plan for ch in row) else -1


def slow(plan):
    def one(r, c):
        seen, layer, d = {(r, c)}, [(r, c)], 0
        while layer:
            if any(plan[y][x] == "E" for y, x in layer):
                return d
            layer = [p for y, x in layer for p in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1))
                     if 0 <= p[0] < len(plan) and 0 <= p[1] < len(plan[0]) and plan[p[0]][p[1]] != "#"
                     and p not in seen and not seen.add(p)]
            d += 1
        return None
    found = [one(r, c) for r in range(len(plan)) for c in range(len(plan[0])) if plan[r][c] == "."]
    return -1 if None in found else max(found, default=0)


def edges():
    return [[["E"]], [["#"]], [["."]], [["E."]], [["E....E"]], [["E.#.", "..#."]], [["EE", "##"]], [["E#."]], [[".#E"]], [["E", "#", "."]], [[".", "#", "E"]]]


def small(r):
    return [["".join(r.choice("....#E") for _ in range(5)) for _ in range(5)]]


def big(r):
    room = [["."] * 300 for _ in range(300)]
    room[0][0] = "E"
    return [[["".join(x) for x in room]]]
