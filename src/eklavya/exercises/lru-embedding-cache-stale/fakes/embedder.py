import hashlib
import threading


class Gate:
    """Makes one embed() call wait until the test lets it go."""

    def __init__(self):
        self.started = threading.Event()
        self.released = threading.Event()

    def wait_started(self, timeout: float = 2.0) -> bool:
        return self.started.wait(timeout)

    def release(self) -> None:
        self.released.set()


class FakeEmbedder:
    """A stand-in for a slow embedding model. The same text always gives the same vector.

    hold(text) returns a Gate: the next embed(text) signals gate.started, then waits until
    gate.release(). Tests use it to line threads up exactly, with no sleeping."""

    def __init__(self):
        self.calls: list[str] = []
        self._holds: dict[str, Gate] = {}

    def vector_for(self, text: str) -> tuple:
        digest = hashlib.sha256(text.encode()).digest()
        return tuple(round(b / 255, 3) for b in digest[:4])

    def hold(self, text: str) -> Gate:
        gate = Gate()
        self._holds[text] = gate
        return gate

    def embed(self, text: str) -> tuple:
        self.calls.append(text)
        gate = self._holds.pop(text, None)
        if gate is not None:
            gate.started.set()
            gate.released.wait(timeout=5)
        return self.vector_for(text)
