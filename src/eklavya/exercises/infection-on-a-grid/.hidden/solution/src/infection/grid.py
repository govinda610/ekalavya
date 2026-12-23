def simulate(grid: list[str], days: int, threshold: int = 1, sick_days: int | None = None,
             immune_days: int | None = None) -> list[str]:
    """The grid after `days` days."""
    state = _start(grid)
    for _ in range(days):
        state = _next_day(state, threshold, sick_days, immune_days)
    return _show(state)


def days_until_quiet(grid: list[str], threshold: int = 1, sick_days: int | None = None,
                     immune_days: int | None = None) -> int | None:
    """The first evening after which nothing ever changes, or None if that never comes."""
    state = _start(grid)
    first_seen, day, last_change = {}, 0, 0
    while True:
        key = tuple(map(tuple, state))
        if key in first_seen:
            # the days since then repeat for ever: quiet only if they all look the same
            return last_change if last_change <= first_seen[key] else None
        first_seen[key] = day
        following = _next_day(state, threshold, sick_days, immune_days)
        day += 1
        if _show(following) != _show(state):
            last_change = day
        state = following


# A plant's state is (character, age): how many days it has been infected or recovered.
def _start(grid):
    return [[(c, 0) for c in row] for row in grid]


def _show(state) -> list[str]:
    return ["".join(c for c, _ in row) for row in state]


def _next_day(state, threshold, sick_days, immune_days):
    return [[_next(state, r, c, threshold, sick_days, immune_days) for c in range(len(row))]
            for r, row in enumerate(state)]


def _next(state, r, c, threshold, sick_days, immune_days):
    kind, age = state[r][c]
    if kind == "#" and sick_days is not None:
        return ("~", 0) if age + 1 >= sick_days else ("#", age + 1)
    if kind == "~" and immune_days is not None:
        return (".", 0) if age + 1 >= immune_days else ("~", age + 1)
    if kind == ".":
        near = sum(state[y][x][0] == "#" for y, x in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1))
                   if 0 <= y < len(state) and 0 <= x < len(state[y]))
        if near >= threshold:
            return ("#", 0)
    return (kind, age)
