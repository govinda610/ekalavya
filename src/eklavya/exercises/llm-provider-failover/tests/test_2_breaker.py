import pytest

from fakes.providers import Clock, FakeProvider
from router.router import Overloaded, Router, Unreachable


@pytest.mark.concept("Inference routing, load balancing, and GPU autoscaling")
def test_a_dead_provider_is_left_alone_for_a_while():
    clock, a, b = Clock(), FakeProvider("a", always=Unreachable("down")), FakeProvider("b")
    router = Router([a, b], clock, limit=3, rest=10)
    for _ in range(8):
        assert router.ask("hi").provider == "b"
    assert a.calls == 3, f"a dead provider was called {a.calls} times"
    clock.now = 10
    router.ask("hi"); router.ask("hi")
    assert a.calls == 4, "one request may try again after the rest"
    clock.now = 29
    router.ask("hi")
    assert a.calls == 4, "the second rest is twice as long"
    clock.now = 30
    router.ask("hi")
    assert a.calls == 5


def test_it_recovers():
    clock, a, b = Clock(), FakeProvider("a", *[Unreachable("down")] * 2), FakeProvider("b")
    router = Router([a, b], clock, limit=2, rest=10)
    router.ask("1"); router.ask("2")
    clock.now = 10
    assert router.ask("3").provider == "a" and router.ask("4").provider == "a"


def test_retry_after_is_respected():
    clock, a, b = Clock(), FakeProvider("a", Overloaded(retry_after=30)), FakeProvider("b")
    router = Router([a, b], clock)
    router.ask("1")
    clock.now = 29
    assert router.ask("2").tried == ["b"]
    clock.now = 30
    assert router.ask("3").provider == "a"


def test_only_failures_in_a_row_count():
    down = Unreachable("down")
    a, b = FakeProvider("a", down, "ok", down, "ok", down, "ok"), FakeProvider("b")
    router = Router([a, b], Clock(), limit=2)
    for _ in range(6):
        router.ask("hi")
    assert a.calls == 6
