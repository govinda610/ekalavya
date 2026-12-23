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
    status = {c["id"]: "waiting" for c in contacts}
    for n in range(rounds):
        waiting = [c for c in contacts if status[c["id"]] == "waiting"]
        if not waiting:
            break
        if n:
            clock.sleep(2 ** (n - 1))
        for i in range(0, len(waiting), BATCH):
            batch = waiting[i:i + BATCH]
            for contact, answer in zip(batch, _send(batch, crm, clock)):
                if answer != "busy":
                    status[contact["id"]] = answer
    lists = {"saved": [], "invalid": [], "waiting": []}
    for contact_id, s in status.items():
        lists[s].append(contact_id)
    return Report(lists["saved"], lists["invalid"], lists["waiting"])


def _send(batch: list[dict], crm, clock) -> list[str]:
    while True:
        try:
            return crm.save(batch)
        except RateLimited as e:
            clock.sleep(e.retry_after)
        except NoAnswer:
            return ["busy"] * len(batch)
