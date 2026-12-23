from agentrun.runner import ToolError


class Killed(BaseException):
    """The process died here."""


class World:
    """What really happened outside. Like real services, it acts once per key."""

    def __init__(self):
        self.sent: list[str] = []
        self.calls: list[str] = []          # every key a tool was called with
        self._answers: dict[str, object] = {}
        self.fail_times = 0                 # the next calls raise ToolError
        self.kill_before: str | None = None # die when the tool is called with this key, before acting
        self.kill_after: str | None = None  # die after acting on this key, before answering

    def _act(self, key, action):
        self.calls.append(key)
        if self.fail_times:
            self.fail_times -= 1
            raise ToolError("503")
        if self.kill_before == key:
            self.kill_before = None
            raise Killed
        if key not in self._answers:
            self._answers[key] = action()
        if self.kill_after == key:
            self.kill_after = None
            raise Killed
        return self._answers[key]

    def lookup(self, key, name):
        return self._act(key, lambda: f"{name.lower()}@x.org")

    def email(self, key, to, text):
        def send():
            self.sent.append(f"{to}: {text}")
            return {"message": len(self.sent)}
        return self._act(key, send)

    def tools(self) -> dict:
        return {"lookup": self.lookup, "email": self.email}


PLAN = [
    {"name": "find", "tool": "lookup", "args": {"name": "Ada"}},
    {"name": "invite", "tool": "email", "args": {"to": "$find", "text": "Meeting at 10"}},
    {"name": "remind", "tool": "email", "args": {"to": "$find", "text": "Starts soon"}},
]
