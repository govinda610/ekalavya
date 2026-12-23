import re


class FakeModel:
    """Reads the prompt's articles and answers with the sentence that shares most words with the
    question. Like a real model it is too eager: it nearly always answers. `lies` maps a word in the
    question to a reply it gives instead."""

    def __init__(self, lies: dict[str, str] | None = None):
        self.lies = lies or {}
        self.prompts: list[str] = []

    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        question = prompt.rsplit("Question:", 1)[-1].strip()
        for word, reply in self.lies.items():
            if word in question.lower():
                return reply
        asked, best = set(re.findall(r"[a-z]{4,}", question.lower())), (0, "", "")
        for number, body in re.findall(r"^Article (\d+)\..*\n((?:(?!Article \d+\.|Question:).*\n?)*)", prompt, flags=re.M):
            for sentence in re.split(r"(?<=\.)\s+", " ".join(body.split())):
                shared = len(asked & set(re.findall(r"[a-z]{4,}", sentence.lower())))
                if shared > best[0]:
                    best = (shared, sentence, number)
        if best[0] < 2:
            return "UNKNOWN"
        return f"ANSWER: {best[1]}\nQUOTE: {best[1]}\nSOURCE: {best[2]}"
