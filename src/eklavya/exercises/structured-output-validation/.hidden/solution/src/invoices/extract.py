import json

from invoices.check import problems

PROMPT = "Read this invoice and answer with JSON only.\n\n"


class ExtractionFailed(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def extract(text: str, model, repairs: int = 2) -> dict:
    """The invoice's data, checked. `model(prompt)` returns the model's answer as text."""
    prompt = PROMPT + text
    for _ in range(repairs + 1):
        answer = model(prompt)
        data = _find_object(answer)
        found = ["answer: not JSON"] if data is None else problems(data, text)
        if not found:
            return data
        prompt = (f"{PROMPT}{text}\n\nYour last answer was:\n{answer}\n\nIt has these problems:\n- "
                  + "\n- ".join(found) + "\n\nAnswer again with the corrected JSON only.")
    raise ExtractionFailed(found)


def _find_object(answer: str) -> dict | None:
    """The first JSON object in the answer, whatever is written around it."""
    decoder = json.JSONDecoder()
    at = answer.find("{")
    while at != -1:
        try:
            return decoder.raw_decode(answer, at)[0]
        except ValueError:
            at = answer.find("{", at + 1)
    return None
