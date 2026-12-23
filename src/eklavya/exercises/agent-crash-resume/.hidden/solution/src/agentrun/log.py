import json
import os
from pathlib import Path


class EventLog:
    """An append-only file of events. Each event is one JSON object on its own line."""

    def __init__(self, path):
        self.path = Path(path)

    def read(self) -> list[dict]:
        """Every complete event, oldest first."""
        text = self.path.read_text(encoding="utf-8") if self.path.exists() else ""
        return [json.loads(line) for line in text.split("\n")[:-1]]

    def append(self, event: dict) -> None:
        """Add one event. It is on disk when this returns."""
        data = self.path.read_bytes() if self.path.exists() else b""
        whole = data.rfind(b"\n") + 1
        with open(self.path, "r+b" if data else "wb") as f:
            f.truncate(whole)
            f.seek(whole)
            f.write((json.dumps(event) + "\n").encode())
            f.flush()
            os.fsync(f.fileno())
