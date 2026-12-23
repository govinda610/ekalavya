import random
import time

from rooms.plan import busiest, plan


def slow(n, meetings):
    until, out = [0] * n, [None] * len(meetings)
    for i in sorted(range(len(meetings)), key=lambda i: meetings[i]):
        start, end = meetings[i]
        free = [r for r in range(n) if until[r] <= start]
        room = free[0] if free else min(range(n), key=lambda r: (until[r], r))
        begin = start if free else until[room]
        until[room] = begin + end - start
        out[i] = (room, begin, until[room])
    return out


def test_against_a_slow_version():
    rng = random.Random(8)
    for _ in range(300):
        starts = rng.sample(range(40), rng.randrange(1, 14))
        meetings = [(s, s + rng.randrange(1, 15)) for s in starts]
        n = rng.randrange(1, 5)
        assert plan(n, meetings) == slow(n, meetings)


def test_quick():
    rng = random.Random(1)
    meetings = [(s, s + rng.randrange(1, 3000)) for s in range(100_000)]
    start = time.perf_counter()
    busiest(1000, meetings)
    assert time.perf_counter() - start < 3


def test_a_room_that_becomes_free_at_the_start_is_free():
    assert plan(2, [(0, 5), (5, 6)]) == [(0, 0, 5), (0, 5, 6)]
