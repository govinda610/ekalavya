from crmsync.sync import NoAnswer, RateLimited


class FakeClock:
    def __init__(self):
        self.sleeps: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)


class FakeCRM:
    """`script` has one step per call, used in order; when it runs out every call is normal.
      ("limit", seconds)   raise RateLimited, save nothing
      ("no_answer", n)     save the first n contacts of the batch, then raise NoAnswer
      ("busy", {ids})      these contacts are "busy", the others are handled normally
    A contact without an "@" in its email is always "invalid"."""

    def __init__(self, script=()):
        self.script = list(script)
        self.calls: list[list[str]] = []
        self.saved: list[str] = []

    def save(self, batch: list[dict]) -> list[str]:
        assert 1 <= len(batch) <= 5, f"the CRM takes 1 to 5 contacts, got {len(batch)}"
        self.calls.append([c["id"] for c in batch])
        kind, value = self.script.pop(0) if self.script else ("ok", None)
        if kind == "limit":
            raise RateLimited(value)
        if kind == "no_answer":
            for c in batch[:value]:
                self._save(c)
            raise NoAnswer("connection reset")
        busy = value if kind == "busy" else set()
        return ["busy" if c["id"] in busy else self._save(c) for c in batch]

    def _save(self, contact: dict) -> str:
        if "@" not in contact["email"]:
            return "invalid"
        if contact["id"] not in self.saved:
            self.saved.append(contact["id"])
        return "saved"
