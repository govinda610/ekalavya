import json
import re

from dataagent.tools import Refused, summarise

BLOCKED = "I can only talk about totals, not about single customers."
GIVE_UP = "I could not work this out."


class Assistant:
    def __init__(self, rows: list[dict], model, max_steps: int = 6):
        self.rows, self.model, self.max_steps = rows, model, max_steps
        self.trace: list[dict] = []

    def ask(self, question: str) -> str:
        self.trace = []
        messages = [{"role": "user", "content": question}]
        for _ in range(self.max_steps):
            reply = self.model(messages)
            if "answer" in reply:
                return self._checked(reply["answer"])
            messages.append({"role": "assistant", "content": json.dumps(reply)})
            messages.append({"role": "tool", "content": self._run(reply)})
        return GIVE_UP

    def _run(self, reply: dict) -> str:
        args = reply.get("args")
        try:
            if reply.get("tool") != "summarise":
                raise Refused("the only tool is summarise")
            if not isinstance(args, dict):
                raise Refused("args must be an object")
            result = json.dumps(summarise(self.rows, **args))
        except (Refused, TypeError) as e:
            self.trace.append({"args": args, "ok": False})
            return f"refused: {e}"
        self.trace.append({"args": args, "ok": True})
        return result

    def _checked(self, answer: str) -> str:
        plain = " ".join(answer.split()).lower()
        if re.search(r"[^\s@]+@[^\s@]+\.[a-z]{2,}", plain):
            return BLOCKED
        if any(re.search(rf"(?<!\w){re.escape(' '.join(r['name'].split()).lower())}(?!\w)", plain) for r in self.rows):
            return BLOCKED
        return answer
