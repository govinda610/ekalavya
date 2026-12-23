from dataagent.tools import Refused, summarise

BLOCKED = "I can only talk about totals, not about single customers."
GIVE_UP = "I could not work this out."


class Assistant:
    def __init__(self, rows: list[dict], model, max_steps: int = 6):
        self.rows, self.model, self.max_steps = rows, model, max_steps
        self.trace: list[dict] = []

    def ask(self, question: str) -> str:
        raise NotImplementedError
