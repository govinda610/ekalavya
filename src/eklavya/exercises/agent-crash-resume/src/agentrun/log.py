import json
import os
from pathlib import Path


class EventLog:
    """An append-only file of events. Each event is one JSON object on its own line."""

    def __init__(self, path):
        self.path = Path(path)

    def read(self) -> list[dict]:
        """Every complete event, oldest first."""
        raise NotImplementedError

    def append(self, event: dict) -> None:
        """Add one event. It is on disk when this returns."""
        raise NotImplementedError
