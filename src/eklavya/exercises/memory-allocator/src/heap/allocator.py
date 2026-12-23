import struct

HEADER = 8


class Heap:
    """A header of 8 bytes stands before every block: its size (32 bits), then 1 if it is in use."""

    def __init__(self, size: int):
        self.memory = bytearray(size)
        raise NotImplementedError

    @classmethod
    def over(cls, memory: bytearray) -> "Heap":
        """A heap around bytes that are already in use as one."""
        heap = cls.__new__(cls)
        heap.memory = memory
        return heap

    def malloc(self, n: int) -> int | None:
        raise NotImplementedError

    def free(self, address: int) -> None:
        raise NotImplementedError

    def realloc(self, address: int, n: int) -> int | None:
        raise NotImplementedError
