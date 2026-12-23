import threading

import pytest

from lru.cache import LRUCache


def test_made_once_for_everybody():
    c, made, go, got = LRUCache(4), [], threading.Event(), []

    def make():
        made.append(1); go.wait(2); return "value"

    threads = [threading.Thread(target=lambda: got.append(c.get_or_make("k", make))) for _ in range(5)]
    for t in threads:
        t.start()
    other = []
    quick = threading.Thread(target=lambda: other.append(c.get_or_make("other", lambda: 1)))
    quick.start(); quick.join(1)
    assert other == [1], "another key had to wait"
    go.set()
    for t in threads:
        t.join(2)
    assert got == ["value"] * 5 and len(made) == 1


def test_an_error_is_not_stored():
    c = LRUCache(4)
    with pytest.raises(ZeroDivisionError):
        c.get_or_make("k", lambda: 1 / 0)
    assert "k" not in c and c.get_or_make("k", lambda: 2) == 2 and c.get_or_make("k", lambda: 3) == 2
    assert (c.hits, c.misses) == (1, 2)
