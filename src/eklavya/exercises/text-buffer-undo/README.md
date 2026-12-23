# A text buffer with undo

The heart of a code editor, in three parts and under an hour, without AI.

## Your job

Write `Buffer` in `src/editor/buffer.py`, part by part. Run the tests with **Run tests**.

## The buffer

**Part 1.** Positions are counted in characters from 0. `insert(at, text)` and `delete(at, count)` change the text; `delete` returns what it removed and stops at the end of the text. `text()` returns everything. `line(n)` returns line `n` (from 0) without its line break; `where(at)` returns `(line, column)`; `at(line, column)` is the reverse and stops at the end of that line. A position outside the text raises `IndexError`.

**Part 2.** `undo()` and `redo()` go one edit back and forward and return whether they could. A new edit after an undo throws the undone edits away. Typing is one edit: an `insert` of a single character right behind the last inserted one joins it, unless it is a line break, or something else happened in between (an undo, redo, delete or another position). An edit that changes nothing is not an edit.

**Part 3.** `edit_all(cursors, text, delete=0)` does the same edit at several positions as one step for undo: at each cursor it first deletes `delete` characters after it, then inserts `text`. The positions are meant for the text before the edit. If two of the deleted ranges overlap, or two cursors are the same, raise `ValueError` and change nothing. It returns where the cursors are afterwards, behind the inserted text, in the order they were given.
