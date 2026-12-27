"""Follow a robot's commands."""
from ._topics import CORE

TITLE, LEVEL, TOPIC, MINUTES = "The cleaning robot", 2, CORE, 14
STATEMENT = """A robot stands in a room of `rows` x `cols` tiles, in the top left corner, and looks to the right. It follows `commands`
one letter at a time: `F` moves one tile forward, `L` and `R` turn it left or right on the spot. Where a wall is in front of it, `F`
does nothing. It cleans every tile it stands on, the first one too. Return how many different tiles are clean at the end."""
PARAMS, RETURNS = [("rows", "int"), ("cols", "int"), ("commands", "str")], "int"
LIMITS = ["`rows` and `cols` are from 1 to 1 000 000 000", "1 to 200 000 commands"]
SAMPLES = [[3, 3, "FFFRFRF"], [1, 1, "FLFLF"]]
WHY = "It cleans (0,0), (0,1), (0,2), bumps into the wall, turns down to (1,2) and then left to (1,1): five tiles."
IDEA = "The room can be huge, so do not build it: keep a set of the tiles visited. Keep the direction as a number in a list of four moves, and a turn is +1 or -1 modulo 4."


def solve(rows, cols, commands):
    moves, d, r, c = [(0, 1), (1, 0), (0, -1), (-1, 0)], 0, 0, 0
    seen = {(0, 0)}
    for x in commands:
        if x == "F":
            nr, nc = r + moves[d][0], c + moves[d][1]
            if 0 <= nr < rows and 0 <= nc < cols:
                r, c = nr, nc
                seen.add((r, c))
        else:
            d = (d + (1 if x == "R" else -1)) % 4
    return len(seen)


def edges():
    return [[1, 5, "FFFFFFF"], [5, 1, "RFFFFFF"], [2, 2, "LF"], [4, 4, "FRFRFRFRF"], [2, 2, "LLLL"]]


def small(r):
    return [r.randint(1, 5), r.randint(1, 5), "".join(r.choice("FFFLR") for _ in range(r.randint(4, 30)))]


def big(r):
    return [[10**9, 10**9, "".join(r.choice("FFFLR") for _ in range(200_000))], [10**9, 10**9, "F" * 200_000]]
