import asyncio

from pipeline.runner import ModelError


class FakeModel:
    """Summarises "x" as "sum:x". `script` maps a document to its steps, used in order:
    "ok", "error" (raises ModelError), "hang" (never answers) or "bug" (raises KeyError)."""

    def __init__(self, script: dict[str, list[str]] | None = None):
        self.script = {doc: list(steps) for doc, steps in (script or {}).items()}
        self.calls: list[str] = []
        self.in_flight = 0
        self.most_in_flight = 0

    async def __call__(self, doc: str) -> str:
        self.calls.append(doc)
        self.in_flight += 1
        self.most_in_flight = max(self.most_in_flight, self.in_flight)
        try:
            for _ in range(3):
                await asyncio.sleep(0)  # let the others run, without real waiting
            steps = self.script.get(doc)
            step = steps.pop(0) if steps else "ok"
            if step == "error":
                raise ModelError("overloaded")
            if step == "bug":
                raise KeyError(doc)
            if step == "hang":
                await asyncio.Event().wait()
            return f"sum:{doc}"
        finally:
            self.in_flight -= 1


class FakeSleep:
    """Records how long the pipeline wanted to wait, without waiting."""

    def __init__(self):
        self.waits: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.waits.append(seconds)
        await asyncio.sleep(0)
