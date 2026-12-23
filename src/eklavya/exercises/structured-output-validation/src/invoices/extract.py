import json

from invoices.check import problems

PROMPT = "Read this invoice and answer with JSON only.\n\n"


class ExtractionFailed(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def extract(text: str, model, repairs: int = 2) -> dict:
    """The invoice's data, checked. `model(prompt)` returns the model's answer as text."""
    raise NotImplementedError
