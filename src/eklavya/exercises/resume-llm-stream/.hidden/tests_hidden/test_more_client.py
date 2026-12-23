import pytest

from fakes.server import FakeServer
from streamclient.client import parse_events, stream_answer

TOKENS = ["one ", "two\n", "", "three: ", "ध्यान", " end"]


@pytest.mark.parametrize("cut", range(0, 260, 9))
@pytest.mark.parametrize("repeat", [0, 3])
def test_any_cut_gives_the_same_answer(cut, repeat):
    server = FakeServer(TOKENS, drops=[cut], repeat=repeat, piece=5)
    assert list(stream_answer(server, lambda s: None)) == TOKENS


def test_progress_resets_the_count_and_the_delay():
    server, sleeps = FakeServer(TOKENS, drops=[0, 70, 0, 70, 0, 0]), []
    assert list(stream_answer(server, sleeps.append, max_retries=3)) == TOKENS
    assert sleeps == [1, 1, 2, 1, 2, 4]


def test_tokens_are_yielded_as_they_arrive():
    server = FakeServer(TOKENS, drops=[70] + [0] * 9)
    stream = stream_answer(server, lambda s: None)
    assert next(stream) == "one "


def test_parser_without_an_id():
    assert list(parse_events(["event: done\ndata: null\n\n"])) == [{"id": None, "event": "done", "data": None}]
