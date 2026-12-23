class ToolError(Exception):
    """The tool failed. Trying again may work."""


class StepFailed(Exception):
    """A step used up its tries."""


def run_plan(run_id: str, plan: list[dict], tools: dict, log, attempts: int = 3) -> dict:
    """Run every step of `plan` that the log does not show as finished.

    A step is {"name": str, "tool": str, "args": dict}. A tool is called as tool(key=key, **args)."""
    results, tries = {}, {}
    for event in log.read():
        if event["type"] == "done":
            results[event["step"]] = event["result"]
        elif event["type"] == "try":
            tries[event["step"]] = tries.get(event["step"], 0) + 1
    for step in plan:
        name = step["name"]
        if name in results:
            continue
        args = {k: results[v[1:]] if isinstance(v, str) and v.startswith("$") else v for k, v in step["args"].items()}
        while name not in results:
            if tries.get(name, 0) >= attempts:
                raise StepFailed(name)
            log.append({"type": "try", "step": name})
            tries[name] = tries.get(name, 0) + 1
            try:
                result = tools[step["tool"]](key=f"{run_id}:{name}", **args)
            except ToolError:
                continue
            log.append({"type": "done", "step": name, "result": result})
            results[name] = result
    return {step["name"]: results[step["name"]] for step in plan}
