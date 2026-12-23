import json

import pytest

from loader.stream import Stream


@pytest.mark.concept("Training at scale: checkpointing, failures and model FLOPs utilisation")
def test_continue_from_any_moment():
    make = lambda: Stream(list(range(10)), 3, seed=5, epochs=3)
    everything = list(make())
    for done in range(len(everything) + 1):
        s = make()
        for _ in range(done):
            next(s)
        saved = json.loads(json.dumps(s.state()))
        again = make()
        again.restore(saved)
        assert list(again) == everything[done:], f"after {done} batches"


def test_state_is_small_and_checked():
    s = Stream(list(range(100_000)), 10, seed=1)
    next(s)
    assert len(json.dumps(s.state())) < 300
    for other in (Stream(list(range(100_000)), 11, seed=1), Stream(list(range(100_000)), 10, seed=2), Stream([1], 10, seed=1)):
        with pytest.raises(ValueError):
            other.restore(s.state())
