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
        raise NotImplementedError
