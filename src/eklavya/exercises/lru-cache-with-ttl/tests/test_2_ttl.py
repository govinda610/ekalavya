from lru.cache import LRUCache


class Clock:
    now = 0

    def __call__(self):
        return self.now


def test_expiry():
    clock = Clock(); c = LRUCache(3, clock)
    c.put("a", 1, ttl=10); c.put("b", 2)
    clock.now = 9; assert c.get("a") == 1 and len(c) == 2
    clock.now = 10; assert c.get("a") is None and len(c) == 1 and "a" not in c


def test_expired_entries_make_room_first():
    clock = Clock(); c = LRUCache(2, clock)
    c.put("old", 1); c.put("short", 2, ttl=5)
    clock.now = 5
    c.put("new", 3)
    assert c.get("old") == 1 and c.get("new") == 3


def test_a_new_value_has_a_new_ttl():
    clock = Clock(); c = LRUCache(2, clock)
    c.put("a", 1, ttl=5); c.put("a", 2)
    clock.now = 99
    assert c.get("a") == 2
