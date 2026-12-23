import copy


class FakeModel:
    """Gives the scripted replies in order. A reply can be a function of the messages so far."""

    def __init__(self, *replies, forever: bool = False):
        self.replies, self.forever = list(replies), forever
        self.seen: list[list[dict]] = []

    def __call__(self, messages: list[dict]) -> dict:
        self.seen.append(copy.deepcopy(messages))
        reply = self.replies[0] if self.forever else self.replies.pop(0)
        return reply(messages) if callable(reply) else reply


def call(**args) -> dict:
    return {"tool": "summarise", "args": args}
