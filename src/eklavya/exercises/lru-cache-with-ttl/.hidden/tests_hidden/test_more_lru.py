import random
import threading
import time

from lru.cache import LRUCache
from tests.test_2_ttl import Clock


def test_random_use_against_a_simple_version():
    rng, clock = random.Random(6), Clock()
    c, simple = LRUCache(4, clock), []                 # [key, value, expires], least recently used first
    for step in range(3000):
        clock.now += rng.random() < 0.3
        simple = [e for e in simple if e[2] is None or e[2] > clock.now]
        key, found = rng.randrange(8), None
        for e in simple:
            if e[0] == key:
                found = e
        if rng.random() < 0.5:
            assert c.get(key) == (found[1] if found else None), step
            if found:
                simple.remove(found); simple.append(found)
        else:
            ttl = rng.choice([None, 1, 5])
            c.put(key, step, ttl)
            if found:
                simple.remove(found)
            elif len(simple) == 4:
                simple.pop(0)
            simple.append([key, step, None if ttl is None else clock.now + ttl])
        assert len(c) == len(simple)


def test_quick_with_many_expiring_entries():
    clock = Clock(); c = LRUCache(50_000, clock)
    start = time.perf_counter()
    for i in range(100_000):
        c.put(i, i, ttl=10_000_000); c.get(i - 10)
    assert time.perf_counter() - start < 4 and len(c) == 50_000


def test_a_waiting_thread_takes_over_after_an_error():
    c, first, calls, got = LRUCache(2), threading.Event(), [], []

    def make():
        calls.append(1)
        if len(calls) == 1:
            first.set(); time.sleep(0.05)
            raise OSError("no")
        return "ok"

    def ask():
        try:
            got.append(c.get_or_make("k", make))
        except OSError:
            got.append("error")

    a, b = threading.Thread(target=ask), threading.Thread(target=ask)
    a.start(); first.wait(2); b.start(); a.join(2); b.join(2)
    assert sorted(got) == ["error", "ok"] and len(calls) == 2
