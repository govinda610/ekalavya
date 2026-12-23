import pytest

from fakes.server import FakeServer
from streamclient.client import AnswerFailed, parse_events, stream_answer

TOKENS = ["Hel", "lo", ", ", "world", "!"]


def test_parser_joins_pieces_and_skips_keep_alives():
    pieces = [": hi\n\nid: 1\neve", "nt: token\ndata: \"a:", " b\"\n", "\nid: 2\nevent: token\nda"]
    assert list(parse_events(pieces)) == [{"id": 1, "event": "token", "data": "a: b"}]


def test_a_good_connection():
    server, sleeps = FakeServer(TOKENS), []
    assert "".join(stream_answer(server, sleeps.append)) == "Hello, world!"
    assert server.connects == [None] and sleeps == []


def test_a_drop_in_the_middle_of_an_event():
    server, sleeps = FakeServer(TOKENS, drops=[100]), []
    assert list(stream_answer(server, sleeps.append)) == TOKENS
    assert len(server.connects) == 2 and server.connects[1] is not None and sleeps == [1]


def test_repeated_events_are_shown_once():
    server = FakeServer(TOKENS, drops=[130, 90], repeat=2)
    text = "".join(stream_answer(server, lambda s: None))
    assert text == "Hello, world!", f"the user saw {text!r}"


def test_a_stream_that_just_ends_is_a_drop_too():
    server = FakeServer(TOKENS, drops=[("end", 60)])
    assert list(stream_answer(server, lambda s: None)) == TOKENS


def test_gives_up_without_progress():
    server, sleeps = FakeServer(TOKENS, drops=[0] * 10), []
    with pytest.raises(ConnectionError):
        list(stream_answer(server, sleeps.append, max_retries=3))
    assert sleeps == [1, 2, 4] and len(server.connects) == 4


def test_a_failed_answer_is_not_retried():
    server = FakeServer(["par"], error="content filter")
    with pytest.raises(AnswerFailed, match="content filter"):
        list(stream_answer(server, lambda s: None))
    assert len(server.connects) == 1
