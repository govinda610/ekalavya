# The agent that must survive a restart

An agent works through a plan for hours: it looks things up, sends emails and books meetings. Deployments restart the process several times a day. Today every restart begins the plan again, and people receive the same email three times.

## Your job

Write `EventLog` in `src/agentrun/log.py` and `run_plan` in `src/agentrun/runner.py` so that every test in `tests/` passes. Run the tests with **Run tests**.

## What is in here

- `src/agentrun/log.py`: `EventLog`, an append-only log in a file: one JSON object per line.
- `src/agentrun/runner.py`: `run_plan`, which runs the plan's steps in order and records them in the log.
- `fakes/tools.py`: fake tools that record what really happened in the outside world, and a way to "kill the process" at a chosen moment.

## Rules

1. Each step's tool gets the step's arguments and `key`, the same text every time this step of this run is tried. Tools ignore a second call with a key they have already acted on and return the first answer.
2. A step whose result is in the log is not run again; its saved result is used.
3. A step may use earlier results: an argument `"$name"` is replaced by the result of the step called `name`.
4. `run_plan` returns `{step name: result}` for all steps, also after a restart.
5. A crash can cut off the log's last line. A half-written last line is ignored and removed before anything new is written. A broken line anywhere else raises `ValueError`.
6. A tool that raises `ToolError` is tried again at once, up to `attempts` tries in all, counting tries from before a restart. After that `run_plan` raises `StepFailed`, and running it again raises `StepFailed` without calling the tool.
