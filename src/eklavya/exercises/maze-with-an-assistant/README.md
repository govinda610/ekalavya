# The maze repo: fix it, extend it, speed it up

This follows the newer onsite round: an unfamiliar repo with failing tests, 60 minutes, three phases. In the real round an AI assistant may be allowed. Here, do it without one first; then do it again as a timed round and explain the algorithm aloud before you type.

## Your job

1. **Fix.** Make `tests/test_1_fix.py` pass. The bugs are in `grid.py` and `solver.py`.
2. **Extend.** Add one-way cells and keys (`tests/test_2_extend.py`).
3. **Speed.** Mazes get large (`tests/test_3_speed.py`).

Run the tests with **Run tests**, or one phase with the command `pytest tests/test_1_fix.py`.

## The maze

A text, one line per row. `#` wall, `.` open, `S` start, `E` exit. `>` `<` `^` `v` are open cells you may only leave in that direction. A small letter is a key, picked up by standing on it; its capital letter is a door that needs that key. Keys are kept. (`S`, `E` and the small letter `v` are not keys or doors.)

## Rules

1. `solve(grid)` returns the shortest list of `(row, column)` steps from `S` to `E`, both included, or `None`. You move up, down, left and right. A cell may be visited more than once when that helps.
2. `Grid.parse` ignores empty lines around the maze and raises `ValueError` unless there is exactly one `S` and one `E`. Rows may have different lengths; what is missing is wall.
3. `draw(grid, path)` returns the maze as text with `*` on the open cells (`.`) of the path; everything else stays as it is.
