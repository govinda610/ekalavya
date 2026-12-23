class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class FakeProvider:
    """`script` holds one step per call: "ok", or an exception to raise. Afterwards it is always ok."""

    def __init__(self, name: str, *script, always=None, during=None):
        self.name, self.script, self.always, self.during = name, list(script), always, during
        self.calls = 0

    def complete(self, prompt: str) -> str:
        self.calls += 1
        if self.during:
            self.during()
        step = self.script.pop(0) if self.script else (self.always or "ok")
        if isinstance(step, Exception):
            raise step
        return f"{self.name}: {prompt}"
