# malloc and free

Write a memory allocator over one block of bytes, the way C's `malloc` does it: everything it needs to remember is stored inside that same block. No lists or dictionaries on the side.

## Your job

Write `Heap` in `src/heap/allocator.py` so that every test in `tests/` passes. Run the tests with **Run tests**.

## Rules

1. `Heap(size)` owns `memory`, a `bytearray` of `size` bytes. `size` is a multiple of 8. The only attribute of a heap is `memory`: a new `Heap` object put around the same bytes with `Heap.over(memory)` must carry on where the old one stopped.
2. `malloc(n)` returns the address (an index into `memory`) of `n` bytes nobody else uses, or `None` if there is no room or `n` is not positive. Addresses are multiples of 8.
3. It takes the first free block from the start that is big enough, and splits it when the rest is large enough to hold another block.
4. `free(address)` gives the block back. Free neighbours become one block at once, on both sides.
5. `free` raises `ValueError` for an address that `malloc` did not return, or that is already free.
6. The cost of a block, beyond its bytes rounded up to a multiple of 8, is at most 8 bytes. `realloc(address, n)` keeps the content, up to the smaller size; it stays in place when the block, together with a free neighbour after it, is large enough. If there is no room it returns `None` and the old block stays as it was.

The bytes of `memory` that you hand out belong to the caller. `struct.pack_into("<I", memory, at, value)` writes a 32-bit number and `struct.unpack_from("<I", memory, at)[0]` reads one.
