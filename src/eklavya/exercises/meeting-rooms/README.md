# Which room is used most?

A reported round ended in a rejection with the right idea and unfinished code. So: explain the plan in two minutes, write it in twenty, and dry-run it before you press Run. Be ready to state the cost of every heap operation.

## Your job

Write `plan` and `busiest` in `src/rooms/plan.py`. Run the tests with **Run tests**.

## Rules

1. There are `n` rooms, 0 to `n - 1`. A meeting is `(start, end)`, the end not included; all starts are different, and the list is in any order.
2. Each meeting takes the free room with the lowest number at its start. If none is free it waits for the room that becomes free first (the lowest number if several do) and then lasts as long as planned. Waiting meetings go in the order of their original starts.
3. `plan(n, meetings)` returns `(room, start, end)` for each meeting, in the order the meetings were given.
4. `busiest(n, meetings)` returns the room with the most meetings, the lowest number if several.
5. 100 000 meetings in 1000 rooms take at most about a second.
