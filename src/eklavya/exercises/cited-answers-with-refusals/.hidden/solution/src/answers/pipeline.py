import math
import re
from dataclasses import dataclass, field

STOPWORDS = set("a an and are as at be by can do does for from how i if in is it its may must of on or that the their this to was what when which who with".split())


@dataclass
class Answer:
    text: str | None
    sources: list[str] = field(default_factory=list)


def load(text: str) -> list[dict]:
    """The articles of the rules, in order; a later version of an article replaces the earlier one."""
    parts = re.split(r"^Article (\d+)\.[ \t]*(.*)$", text, flags=re.M)
    articles = {}
    for number, title, body in zip(parts[1::3], parts[2::3], parts[3::3]):
        articles[number] = {"id": number, "title": title.strip(), "text": body.strip()}
    return list(articles.values())


def _words(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words if w not in STOPWORDS]


class Search:
    def __init__(self, articles: list[dict]):
        self.articles = articles
        self._words = [(set(_words(a["title"])), set(_words(a["text"]))) for a in articles]

    def top(self, question: str, k: int = 3) -> list[dict]:
        scored = []
        for i, (title, body) in enumerate(self._words):
            score = sum(self._weight(w) * (2 if w in title else 1) for w in set(_words(question)) if w in title | body)
            if score:
                scored.append((-score, i))
        return [self.articles[i] for _, i in sorted(scored)[:k]]

    def _weight(self, word: str) -> float:
        found = sum(word in title | body for title, body in self._words)
        return math.log(1 + len(self._words) / found)


class Pipeline:
    def __init__(self, rules: str, model, k: int = 3):
        self.search, self.model, self.k = Search(load(rules)), model, k

    def ask(self, question: str) -> Answer:
        articles = self.search.top(question, self.k)
        if not articles:
            return Answer(None)
        context = "\n\n".join(f"Article {a['id']}. {a['title']}\n{a['text']}" for a in articles)
        reply = self.model(f"Answer only from these articles, or say UNKNOWN.\n\n{context}\n\nQuestion: {question}")
        found = dict(re.findall(r"^(ANSWER|QUOTE|SOURCE):[ \t]*(.+)$", reply, flags=re.M))
        source = next((a for a in articles if a["id"] == found.get("SOURCE", "").strip()), None)
        if not source or not found.get("ANSWER") or not _stands_in(found.get("QUOTE", ""), source["text"]):
            return Answer(None)
        return Answer(found["ANSWER"].strip(), [source["id"]])


def _stands_in(quote: str, text: str) -> bool:
    quote = " ".join(quote.split()).strip('"')
    return bool(quote) and quote in " ".join(text.split())
