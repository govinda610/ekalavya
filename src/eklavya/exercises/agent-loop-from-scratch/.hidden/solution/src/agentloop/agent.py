import json
from dataclasses import dataclass, field
from typing import Callable


@dataclass
class Tool:
    name: str
    description: str
    params: dict[str, type]              # every parameter is required
    run: Callable
    needs_approval: bool = False


@dataclass
class Result:
    answer: str
    stopped: str                         # "answer", "limit" or "stuck"
    messages: list[dict] = field(default_factory=list)
    steps: int = 0


class Agent:
    def __init__(self, model, tools: list[Tool], approve=lambda name, args: False, max_steps: int = 10,
                 max_result: int = 2000):
        self.model = model
        self.tools = {t.name: t for t in tools}
        self.approve = approve
        self.max_steps = max_steps
        self.max_result = max_result

    def run(self, task: str) -> Result:
        messages = [{"role": "user", "content": task}]
        shown = [{"name": t.name, "description": t.description, "params": {k: v.__name__ for k, v in t.params.items()}}
                 for t in self.tools.values()]
        last, repeats = None, 0
        for step in range(1, self.max_steps + 1):
            reply = self.model(messages, shown)
            messages.append(reply)
            calls = reply.get("tool_calls") or []
            if not calls:
                return Result(reply["content"], "answer", messages, step)
            asked = json.dumps([(c["name"], c["args"]) for c in calls], sort_keys=True)
            repeats = repeats + 1 if asked == last else 1
            last = asked
            stuck = repeats == 3
            for call in calls:
                content = "error: not run, you asked for exactly this twice before" if stuck else self._call(call)
                messages.append({"role": "tool", "id": call["id"], "content": content})
            if stuck:
                return Result(reply["content"], "stuck", messages, step)
        return Result(reply["content"], "limit", messages, self.max_steps)

    def _call(self, call: dict) -> str:
        tool, args = self.tools.get(call["name"]), call["args"]
        if tool is None:
            return f"error: there is no tool {call['name']!r}. Tools: {', '.join(self.tools)}"
        problem = _wrong_args(tool, args)
        if problem:
            return f"error: {problem}"
        if tool.needs_approval and self.approve(tool.name, args) is not True:
            return f"denied: {tool.name} was not approved"
        try:
            value = tool.run(**args)
            text = value if isinstance(value, str) else json.dumps(value)
        except Exception as e:
            return f"error: {tool.name} failed with {type(e).__name__}: {e}"
        while "</tool_result>" in text:      # removing one could put another together
            text = text.replace("</tool_result>", "")
        if len(text) > self.max_result:
            text = text[:self.max_result] + f"[cut: {len(text)} characters in all]"
        return f'<tool_result name="{tool.name}">{text}</tool_result>'


def _wrong_args(tool: Tool, args) -> str:
    if not isinstance(args, dict):
        return "the arguments must be an object"
    missing = [k for k in tool.params if k not in args]
    extra = [k for k in args if k not in tool.params]
    wrong = [k for k, kind in tool.params.items() if k in args and not _fits(args[k], kind)]
    return "; ".join([f"{k} is missing" for k in missing] + [f"{k} is not a parameter of {tool.name}" for k in extra]
                     + [f"{k} must be {tool.params[k].__name__}" for k in wrong])


def _fits(value, kind: type) -> bool:
    if isinstance(value, bool) and kind is not bool:
        return False
    return isinstance(value, (int, float) if kind is float else kind)
