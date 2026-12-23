import copy


class FakeModel:
    """Replies with the scripted steps in order. A step is a text (the answer) or a list of
    (tool name, arguments). With `forever`, the last step is repeated."""

    def __init__(self, *steps, forever: bool = False):
        self.steps, self.forever = list(steps), forever
        self.seen: list[list[dict]] = []
        self.tools: list[dict] = []
        self._ids = 0

    def __call__(self, messages, tools):
        self.seen.append(copy.deepcopy(messages))
        self.tools = tools
        step = self.steps[0] if self.forever and len(self.steps) == 1 else self.steps.pop(0)
        if isinstance(step, str):
            return {"role": "assistant", "content": step, "tool_calls": []}
        calls = []
        for name, args in step:
            self._ids += 1
            calls.append({"id": f"call{self._ids}", "name": name, "args": args})
        return {"role": "assistant", "content": "thinking", "tool_calls": calls}
