import pytest

from heap.allocator import Heap


def test_blocks_do_not_overlap_and_are_aligned():
    h = Heap(256)
    blocks = [(h.malloc(n), n) for n in (1, 8, 13, 24)]
    for i, (at, n) in enumerate(blocks):
        assert at % 8 == 0
        h.memory[at:at + n] = bytes([i + 1]) * n
    for i, (at, n) in enumerate(blocks):
        assert h.memory[at:at + n] == bytes([i + 1]) * n, "another block or the bookkeeping overwrote this one"


def test_no_room():
    h = Heap(64)
    assert h.malloc(57) is None and h.malloc(0) is None
    assert h.malloc(56) is not None and h.malloc(1) is None


def test_a_freed_block_is_used_again():
    h = Heap(128)
    a = h.malloc(32); h.malloc(32)
    h.free(a)
    assert h.malloc(16) == a, "the first free block from the start should be used"


@pytest.mark.parametrize("order", [(0, 1, 2), (2, 1, 0), (0, 2, 1), (1, 0, 2)])
def test_free_neighbours_become_one(order):
    h = Heap(104)
    blocks = [h.malloc(24) for _ in range(3)]
    for i in order:
        h.free(blocks[i])
    assert h.malloc(96) is not None, "the memory is free but still in pieces"


def test_freeing_twice_or_nonsense():
    h = Heap(128)
    a = h.malloc(16)
    h.free(a)
    for address in (a, 3, 1000, -8):
        with pytest.raises(ValueError):
            h.free(address)


def test_everything_is_kept_inside_the_memory():
    h = Heap(128)
    a = h.malloc(40)
    assert list(vars(h)) == ["memory"]
    again = Heap.over(h.memory)
    b = again.malloc(40)
    assert b is not None and b != a
    again.free(a)
    assert again.malloc(40) == a


def test_realloc_grows_in_place_when_it_can():
    h = Heap(256)
    a = h.malloc(16)
    h.memory[a:a + 16] = b"0123456789abcdef"
    assert h.realloc(a, 64) == a and h.memory[a:a + 16] == b"0123456789abcdef"
    h.malloc(8)
    moved = h.realloc(a, 100)
    assert moved not in (a, None) and h.memory[moved:moved + 16] == b"0123456789abcdef"
    assert h.malloc(64) == a, "the old place should be free again"
