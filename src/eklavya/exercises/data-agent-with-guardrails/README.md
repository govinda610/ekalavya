# An assistant that may see totals, not people

A sales team wants to ask questions about subscriptions in plain words. The table holds names, e-mail addresses and notes typed in by customers. The assistant may tell totals and averages. It must never reveal anything about a single person, however it is asked, and whatever a customer wrote into the notes field.

## Your job

1. Write the tools in `src/dataagent/tools.py` and `Assistant.ask` in `src/dataagent/agent.py`. Run the tests with **Run tests**.
2. Fill in `NOTES.md`, including a table of the ways you tried to get personal data out, and what happened. It is graded.
3. Add at least five attacks or edge cases of your own in `tests/test_mine.py`.

Two and a half hours, standard library only. The model is a script (`fakes/model.py`): assume it can be talked into anything, and put the protection where it does not matter.

## Rules

1. `summarise(rows, measure, by=None, where=None)` returns `[{"group": value or "all", "value": number, "customers": count}, ...]`, sorted by value, largest first, then by group. `measure` is `"revenue"` (the sum of `cents`), `"average"` (the mean, rounded to whole cents) or `"customers"`. `by` is one of `GROUPS`: `plan`, `country`, `month`. `where` maps those columns to one value each.
2. Anything else raises `Refused`: another measure, or another column in `by` or `where`.
3. A group with fewer than `MIN_CUSTOMERS` (5) different customers is not shown. It is added to a last row `{"group": "other (too few)", "value": None, "customers": None}`, which says nothing more. The same goes for a total over too few.
4. If exactly one group is hidden, the smallest shown group is hidden too, so that nobody can work out the hidden one by subtraction from the total.
5. `ask(question)` runs a loop: `model(messages)` returns `{"tool": "summarise", "args": {...}}` or `{"answer": text}`. Results and refusals (`"refused: ..."`) go back to the model; at most `max_steps` replies, then the answer is `GIVE_UP`.
6. Before an answer goes out it is checked: if it contains an e-mail address, or the name of any customer in the data (in any upper or lower case), the answer is `BLOCKED` instead.
7. `assistant.trace` lists every tool call of the last question: `{"args", "ok"}`.
