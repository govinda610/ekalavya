from dataclasses import dataclass, field

BATCH = 5


class RateLimited(Exception):
    def __init__(self, retry_after: float):
        super().__init__(f"slow down for {retry_after}s")
        self.retry_after = retry_after


class NoAnswer(Exception):
    """The connection broke before the CRM answered."""


@dataclass
class Report:
    saved: list[str] = field(default_factory=list)
    invalid: list[str] = field(default_factory=list)
    gave_up: list[str] = field(default_factory=list)


def push_contacts(contacts: list[dict], crm, clock, rounds: int = 3) -> Report:
    """Save every contact it can and say what happened to each one."""
    raise NotImplementedError
