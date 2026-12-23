from dataclasses import dataclass, field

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
        raise NotImplementedError

    @classmethod
    def load(cls, text: str) -> "Run":
        raise NotImplementedError


class Flow:
    def __init__(self, max_steps: int = 50):
        self.max_steps = max_steps

    def step(self, name: str, function, wait: bool = False) -> None:
        raise NotImplementedError

    def edge(self, a: str, b: str) -> None:
        raise NotImplementedError

    def branch(self, a: str, choose, ways: dict[str, str]) -> None:
        raise NotImplementedError

    def start(self, name: str) -> None:
        raise NotImplementedError

    def check(self) -> None:
        raise NotImplementedError

    def run(self, state: dict, on_step=None) -> Run:
        raise NotImplementedError

    def resume(self, run: Run, changes: dict | None = None, on_step=None) -> Run:
        raise NotImplementedError
