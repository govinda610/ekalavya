# A small workflow engine

LangGraph and tools like it run a lot of agents. Build the core of one yourself: named steps, a shared state, branches, loops, a stop for a human, and a way to continue after a crash. Tests are mandatory in this assignment, and so are notes.

## Your job

1. Write `Flow` in `src/flow/engine.py`. Run the tests with **Run tests**.
2. Write tests of your own in `tests/test_mine.py`: at least four, for behaviour the given tests do not cover.
3. Fill in `NOTES.md`. It is graded.

Two hours, standard library only, no AI for the first hour if you want the practice to count.

## Rules

1. `flow.step(name, function)` adds a step. The function gets a copy of the state (a dict) and returns a dict of changes, or `None`. `flow.edge(a, b)` goes from `a` to `b` afterwards; `flow.branch(a, choose, {label: step})` calls `choose(state)` with the state after `a` and follows the label. `END` is the end. `flow.start(name)` sets the first step.
2. `flow.check()` raises `FlowError` naming every problem: no start; an edge or branch from or to a step that does not exist; a step with no way on; a step with both an edge and a branch, or two edges; a step that cannot be reached; no way from some reachable step to `END`. `run` and `resume` check first.
3. `flow.run(state)` returns `Run(state, status, at, path)`. `status` is `"done"`, `"waiting"`, `"failed"` or `"limit"`. `path` lists the finished steps. The state you passed in is not changed.
4. After `max_steps` finished steps without reaching `END` the status is `"limit"`, and `at` is the step that would have come next.
5. If a step or a `choose` raises, or a step returns something that is not a dict, the status is `"failed"`, `at` is the step, `error` the text, and the state is as it was before that step.
6. `flow.step(name, function, wait=True)` stops before the step with `"waiting"`. `flow.resume(run, changes)` merges the changes into the state and continues with that step. `resume` also continues a `"failed"` or `"limit"` run, with a fresh step count. Resuming a `"done"` run raises `FlowError`.
7. `run.save()` returns text, and `Run.load(text)` gives an equal run, so that another process can continue it. `flow.run(..., on_step=f)` and `resume(..., on_step=f)` call `f(run)` after every finished step, with a run that can be saved and resumed.
