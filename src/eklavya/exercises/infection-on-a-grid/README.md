# An infection on a grid, in five parts

Plants stand in a grid and an infection spreads from neighbour to neighbour. Each part adds one rule to the code you already have, so make the first version easy to extend. People who fail usually reach part 3 and find they have to start again.

## Your job

Write `simulate` and `days_until_quiet` in `src/infection/grid.py`, part by part: `tests/test_1_spread.py` to `test_5_quiet.py`. Run one part with the command `pytest tests/test_1_spread.py`.

## The grid

A list of texts, one character per plant: `.` healthy, `#` infected, `X` immune (never infected), `~` recovered. Neighbours are up, down, left and right. All changes of one day happen together, based on the evening before.

**Part 1.** `simulate(grid, days)` returns the grid after that many days: a healthy plant with at least one infected neighbour becomes infected. The input is not changed.

**Part 2.** `threshold=n`: it takes at least `n` infected neighbours.

**Part 3.** `sick_days=d`: an infected plant is infectious for `d` days after the day it was infected, then it is recovered. A plant infected in the starting grid counts as infected on day 0, so it recovers on day `d`. A recovered plant can neither infect nor be infected. `None` means it never recovers.

**Part 4.** `immune_days=m`: a recovered plant becomes healthy again `m` days after it recovered, and can be infected from the next day on. `None` means never.

**Part 5.** `days_until_quiet(grid, **rules)` is the number of the first evening after which the grid never changes again, or `None` if it keeps changing for ever. A `~` in the starting grid recovered on day 0.
