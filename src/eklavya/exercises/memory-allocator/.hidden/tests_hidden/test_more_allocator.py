import random

import pytest

from heap.allocator import Heap


def test_random_use_never_mixes_blocks_and_ends_whole():
    rng = random.Random(5)
    h, live = Heap(2048), {}
    for step in range(3000):
        if live and rng.random() < 0.5:
            at = rng.choice(list(live))
            if rng.random() < 0.3:
                n = rng.randrange(1, 120)
                old = live[at]
                new = h.realloc(at, n)
                if new is not None:
                    del live[at]
                    assert h.memory[new:new + min(n, len(old))] == old[:n], step
                    live[new] = bytes([step % 251]) * n
                    h.memory[new:new + n] = live[new]
            else:
                live.pop(at); h.free(at)
        else:
            n = rng.randrange(1, 120)
            at = h.malloc(n)
            if at is not None:
                assert at not in live and at + n <= 2048
                live[at] = bytes([step % 251]) * n
                h.memory[at:at + n] = live[at]
        for at, content in live.items():
            assert h.memory[at:at + len(content)] == content, step
    for at in live:
        h.free(at)
    assert h.malloc(2048 - 8) is not None


def test_overhead_is_at_most_eight_bytes():
    h, count = Heap(1600), 0
    while h.malloc(8) is not None:
        count += 1
    assert count == 100


def test_a_failed_realloc_leaves_the_block_alone():
    h = Heap(64)
    a = h.malloc(16); h.malloc(16)
    h.memory[a:a + 3] = b"abc"
    assert h.realloc(a, 40) is None and h.memory[a:a + 3] == b"abc"
    h.free(a)
    with pytest.raises(ValueError):
        h.realloc(a, 8)


def test_shrinking_gives_memory_back():
    h = Heap(128)
    a = h.malloc(120)
    assert h.realloc(a, 8) == a and h.malloc(100) is not None
