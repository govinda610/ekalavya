import json
from typing import Callable, Iterable, Iterator


class AnswerFailed(Exception):
    """The server said the answer cannot be completed."""


def parse_events(pieces: Iterable[str]) -> Iterator[dict]:
    """Turn text pieces into events: {"id": int or None, "event": str, "data": value}. Yields an
    event as soon as its empty line has arrived. A cut-off event at the end is dropped."""
    raise NotImplementedError


def stream_answer(server, sleep: Callable[[float], None], max_retries: int = 3) -> Iterator[str]:
    """Yield the answer's tokens, reconnecting when the connection drops."""
    raise NotImplementedError
