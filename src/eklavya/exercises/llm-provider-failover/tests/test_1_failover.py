import pytest

from fakes.providers import Clock, FakeProvider
from router.router import AllFailed, BadRequest, Overloaded, Router, Unreachable


def test_the_first_one_answers():
    a, b = FakeProvider("a"), FakeProvider("b")
    answer = Router([a, b], Clock()).ask("hi")
    assert (answer.text, answer.provider, answer.tried, b.calls) == ("a: hi", "a", ["a"], 0)


def test_the_next_one_helps_out():
    a, b, c = FakeProvider("a", Unreachable("no route")), FakeProvider("b", Overloaded()), FakeProvider("c")
    assert Router([a, b, c], Clock()).ask("hi").tried == ["a", "b", "c"]


def test_a_bad_request_is_not_sent_around():
    a, b = FakeProvider("a", *[BadRequest("too long")] * 5), FakeProvider("b")
    router = Router([a, b], Clock(), limit=2)
    for _ in range(5):
        with pytest.raises(BadRequest):
            router.ask("hi")
    assert b.calls == 0 and router.ask("hi").provider == "a", "bad requests must not open the breaker"


def test_nobody_answers():
    a, b = FakeProvider("a", always=Unreachable("no route")), FakeProvider("b", always=Overloaded("busy", retry_after=50))
    router = Router([a, b], Clock())
    with pytest.raises(AllFailed) as e:
        router.ask("hi")
    assert e.value.reasons == {"a": "no route", "b": "busy"}
    with pytest.raises(AllFailed) as e:
        router.ask("hi")
    assert e.value.reasons == {"a": "no route", "b": "resting"}
