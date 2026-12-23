from dataclasses import dataclass, field

STOPWORDS = set("a an and are as at be by can do does for from how i if in is it its may must of on or that the their this to was what when which who with".split())


@dataclass
class Answer:
    text: str | None
    sources: list[str] = field(default_factory=list)


def load(text: str) -> list[dict]:
    """The articles of the rules, in order."""
    raise NotImplementedError


class Search:
    def __init__(self, articles: list[dict]):
        raise NotImplementedError

    def top(self, question: str, k: int = 3) -> list[dict]:
        raise NotImplementedError


class Pipeline:
    def __init__(self, rules: str, model, k: int = 3):
        self.rules, self.model, self.k = rules, model, k

    def ask(self, question: str) -> Answer:
        raise NotImplementedError
