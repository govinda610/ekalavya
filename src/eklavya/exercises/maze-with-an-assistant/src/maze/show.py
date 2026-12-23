from maze.grid import Grid


def draw(grid: Grid, path: list[tuple[int, int]]) -> str:
    """The maze with `*` on the open cells of the path."""
    on_path = set(path)
    return "\n".join(
        "".join("*" if (c, r) in on_path and cell == "." else cell for c, cell in enumerate(row))
        for r, row in enumerate(grid.rows))
