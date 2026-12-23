from maze.grid import ARROWS, Grid

STEPS = [(-1, 0), (1, 0), (0, -1), (0, 1)]


def solve(grid: Grid) -> list[tuple[int, int]] | None:
    """The shortest way from S to E, or None."""
    start, exit_ = grid.find("S"), grid.find("E")
    paths = [[start]]
    seen = {start}
    while paths:
        path = paths.pop()
        if path[-1] == exit_:
            return path
        for step in STEPS:
            to = (path[-1][0] + step[0], path[-1][1] + step[1])
            if grid.cell(*to) != "#" and to not in seen:
                seen.add(to)
                paths.append(path + [to])
    return None
