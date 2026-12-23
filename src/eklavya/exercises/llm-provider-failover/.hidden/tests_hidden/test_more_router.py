import pytest

from fakes.providers import Clock, FakeProvider
from router.router import BadRequest, Router, Unreachable


def opened(a, **options):
    clock = Clock()
    b = FakeProvider("b")
    router = Router([a, b], clock, limit=1, rest=10, **options)
    router.ask("x")
    clock.now = 10
    return router, clock, b


def test_only_one_request_at_a_time_tries_a_half_open_provider():
    inner = []
    a = FakeProvider("a", Unreachable("down"))
    router, _, _ = opened(a)
    a.during = lambda: inner.append(router.ask("meanwhile").provider)
    assert router.ask("probe").provider == "a" and inner == ["b"] and a.calls == 2


def test_a_bad_request_as_the_half_open_try_does_not_lock_it():
    a = FakeProvider("a", Unreachable("down"), BadRequest("bad"))
    router, _, _ = opened(a)
    with pytest.raises(BadRequest):
        router.ask("x")
    assert router.ask("y").provider == "a"


def test_a_bug_in_the_provider_does_not_lock_it_either():
    a = FakeProvider("a", Unreachable("down"), KeyError("bug"))
    router, _, _ = opened(a)
    with pytest.raises(KeyError):
        router.ask("x")
    assert router.ask("y").provider == "a"


def test_the_rest_grows_up_to_a_limit_and_resets_after_success():
    down = Unreachable("down")
    a = FakeProvider("a", down, down, down, down, "ok", down)
    router, clock, _ = opened(a, max_rest=25)
    calls = []
    for now in range(10, 130):
        clock.now = now
        before = a.calls
        router.ask("x")
        if a.calls > before:
            calls.append(now)
    assert calls[:4] == [10, 30, 55, 80], calls[:6]
    assert calls[4] == 81 and calls[5] == 91, "after a success the rest starts at 10 again"
