class ToolError(Exception):
    """The tool failed. Trying again may work."""


class StepFailed(Exception):
    """A step used up its tries."""


def run_plan(run_id: str, plan: list[dict], tools: dict, log, attempts: int = 3) -> dict:
    """Run every step of `plan` that the log does not show as finished.

    A step is {"name": str, "tool": str, "args": dict}. A tool is called as tool(key=key, **args)."""
    raise NotImplementedError
