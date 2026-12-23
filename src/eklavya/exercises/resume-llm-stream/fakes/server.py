import json


class FakeServer:
    """Sends `tokens` as events 1, 2, 3 ... then `done` (or `error`).

    `drops`: one entry per connection. A number drops the connection after that many characters;
    ("end", n) ends the stream quietly there instead; None sends everything.
    `repeat`: how many already received events are sent again after a reconnect."""

    def __init__(self, tokens, drops=(), repeat=0, error=None, piece=7):
        self.tokens, self.drops, self.repeat, self.error, self.piece = tokens, list(drops), repeat, error, piece
        self.connects: list = []

    def connect(self, last_id):
        self.connects.append(last_id)
        start = max(0, (last_id or 0) - self.repeat)
        text = ": keep-alive\n\n"
        for i, token in enumerate(self.tokens[start:], start + 1):
            text += f"id: {i}\nevent: token\ndata: {json.dumps(token)}\n\n"
        text += f"event: error\ndata: {json.dumps(self.error)}\n\n" if self.error else "event: done\ndata: null\n\n"
        drop = self.drops.pop(0) if self.drops else None
        quiet, at = (True, drop[1]) if isinstance(drop, tuple) else (False, drop)
        body = text if at is None else text[:at]
        for i in range(0, len(body), self.piece):
            yield body[i:i + self.piece]
        if at is not None and not quiet:
            raise ConnectionError("dropped")
