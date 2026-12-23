import pytest

from lru.cache import LRUCache


@pytest.mark.concept("DS&A: linked lists, stacks, queues")
def test_the_one_used_longest_ago_goes():
    c = LRUCache(2)
    c.put("a", 1); c.put("b", 2); c.get("a"); c.put("c", 3)
    assert (c.get("a"), c.get("b"), c.get("c")) == (1, None, 3)
    c.put("a", 9); c.put("d", 4)
    assert c.get("a") == 9 and "c" not in c


def test_looking_is_not_using():
    c = LRUCache(2)
    c.put("a", 1); c.put("b", 2)
    assert "a" in c and len(c) == 2
    c.put("c", 3)
    assert "a" not in c


def test_none_is_a_value():
    c = LRUCache(1)
    c.put("a", None)
    assert "a" in c and c.get("a", "default") is None and c.get("b", "default") == "default"
    with pytest.raises(ValueError):
        LRUCache(0)
