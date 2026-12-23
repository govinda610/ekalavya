from collections import deque

from maze.grid import ARROWS, Grid

STEPS = [(-1, 0), (1, 0), (0, -1), (0, 1)]


def solve(grid: Grid) -> list[tuple[int, int]] | None:
    """The shortest way from S to E, or None."""
    start, exit_ = grid.find("S"), grid.find("E")
    first = (start, frozenset())
    came_from = {first: None}
    queue = deque([first])
    while queue:
        state = queue.popleft()
        place, keys = state
        if place == exit_:
            path = []
            while state:
                path.append(state[0])
                state = came_from[state]
            return path[::-1]
        here = grid.cell(*place)
        for step in [ARROWS[here]] if here in ARROWS else STEPS:
            to = (place[0] + step[0], place[1] + step[1])
            cell = grid.cell(*to)
            if cell == "#" or (cell.isupper() and cell not in "SE" and cell.lower() not in keys):
                continue
            new = (to, keys | {cell} if cell.islower() and cell not in ARROWS else keys)
            if new not in came_from:
                came_from[new] = state
                queue.append(new)
    return None
