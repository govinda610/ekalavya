import copy
import json
from dataclasses import asdict, dataclass, field

END = "END"


class FlowError(Exception):
    """The flow is not put together correctly, or cannot be continued."""


@dataclass
class Run:
    state: dict
    status: str = "running"
    at: str = END                       # the step to continue with
    path: list[str] = field(default_factory=list)
    error: str = ""

    def save(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def load(cls, text: str) -> "Run":
        return cls(**json.loads(text))


class Flow:
    def __init__(self, max_steps: int = 50):
        self.max_steps = max_steps
        self._first = ""
        self._steps: dict[str, tuple] = {}                       # name -> (function, wait)
        self._ways: list[tuple[str, object, dict[str, str]]] = []  # (from, choose or None, label -> to)

    def step(self, name: str, function, wait: bool = False) -> None:
        if name in self._steps or name == END:
            raise FlowError(f"there is already a step {name}")
        self._steps[name] = (function, wait)

    def edge(self, a: str, b: str) -> None:
        self._ways.append((a, None, {"": b}))

    def branch(self, a: str, choose, ways: dict[str, str]) -> None:
        self._ways.append((a, choose, dict(ways)))

    def start(self, name: str) -> None:
        self._first = name

    def check(self) -> None:
        problems = []
        if self._first not in self._steps:
            problems.append(f"the start {self._first!r} is not a step" if self._first else "there is no start")
        out: dict[str, set[str]] = {name: set() for name in self._steps}
        for a, _, ways in self._ways:
            problems += [f"{x} is not a step" for x in ways.values() if x not in self._steps and x != END]
            if a not in self._steps:
                problems.append(f"{a} is not a step")
                continue
            if out[a]:
                problems.append(f"{a} has more than one way on")
            out[a] |= set(ways.values())
        problems += [f"{name} has no way on" for name, to in out.items() if not to]
        if not problems:
            reached = _spread({self._first}, out)
            problems += [f"{name} cannot be reached" for name in out if name not in reached]
            back: dict[str, set[str]] = {}
            for a, to in out.items():
                for b in to:
                    back.setdefault(b, set()).add(a)
            ends = _spread({END}, back)
            problems += [f"{name} never gets to the end" for name in out if name in reached and name not in ends]
        if problems:
            raise FlowError("; ".join(dict.fromkeys(problems)))

    def run(self, state: dict, on_step=None) -> Run:
        self.check()
        return self._go(Run(copy.deepcopy(state), at=self._first), on_step, resumed=False)

    def resume(self, run: Run, changes: dict | None = None, on_step=None) -> Run:
        self.check()
        if run.status == "done" or run.at not in self._steps:
            raise FlowError("this run cannot be continued")
        state = {**copy.deepcopy(run.state), **(changes or {})}
        return self._go(Run(state, at=run.at, path=list(run.path)), on_step, resumed=run.status == "waiting")

    def _go(self, run: Run, on_step, resumed: bool) -> Run:
        ways = {a: (choose, to) for a, choose, to in self._ways}
        for _ in range(self.max_steps):
            if run.at == END:
                break
            function, wait = self._steps[run.at]
            if wait and not resumed:
                run.status = "waiting"
                return run
            resumed = False
            try:
                changes = function(copy.deepcopy(run.state))
                if changes is not None and not isinstance(changes, dict):
                    raise TypeError(f"a step must return a dict, not {type(changes).__name__}")
                state = {**run.state, **(changes or {})}
                choose, to = ways[run.at]
                label = choose(copy.deepcopy(state)) if choose else ""
                if label not in to:
                    raise ValueError(f"there is no way {label!r}")
            except Exception as e:
                run.status, run.error = "failed", f"{type(e).__name__}: {e}"
                return run
            run.state, run.path, run.at = state, run.path + [run.at], to[label]
            if on_step:
                on_step(copy.deepcopy(run))
        run.status = "done" if run.at == END else "limit"
        return run


def _spread(found: set[str], ways: dict[str, set[str]]) -> set[str]:
    """Everything that can be reached from `found`."""
    todo = list(found)
    while todo:
        for b in ways.get(todo.pop(), set()) - found:
            found.add(b)
            todo.append(b)
    return found
