import json
from typing import Callable, Iterable, Iterator


class AnswerFailed(Exception):
    """The server said the answer cannot be completed."""


def parse_events(pieces: Iterable[str]) -> Iterator[dict]:
    """Turn text pieces into events: {"id": int or None, "event": str, "data": value}. Yields an
    event as soon as its empty line has arrived. A cut-off event at the end is dropped."""
    buffer, fields = "", {}
    for piece in pieces:
        buffer += piece
        while "\n" in buffer:
            line, buffer = buffer.split("\n", 1)
            if not line:
                if fields:
                    yield {"id": int(fields["id"]) if "id" in fields else None,
                           "event": fields.get("event", ""), "data": json.loads(fields.get("data", "null"))}
                    fields = {}
            elif not line.startswith(":"):
                name, _, value = line.partition(":")
                fields[name] = value.strip()


def stream_answer(server, sleep: Callable[[float], None], max_retries: int = 3) -> Iterator[str]:
    """Yield the answer's tokens, reconnecting when the connection drops."""
    last_id, retries = None, 0
    while True:
        try:
            for event in parse_events(server.connect(last_id)):
                if event["event"] == "done":
                    return
                if event["event"] == "error":
                    raise AnswerFailed(event["data"])
                if last_id is None or event["id"] > last_id:
                    last_id, retries = event["id"], 0
                    yield event["data"]
        except ConnectionError:
            pass
        if retries >= max_retries:
            raise ConnectionError(f"no progress after {max_retries} reconnects")
        sleep(2 ** retries)
        retries += 1
