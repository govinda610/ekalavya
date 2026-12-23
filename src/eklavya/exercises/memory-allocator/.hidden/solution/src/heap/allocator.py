import struct

HEADER = 8


class Heap:
    """A header of 8 bytes stands before every block: its size (32 bits), then 1 if it is in use."""

    def __init__(self, size: int):
        self.memory = bytearray(size)
        self._write(0, size - HEADER, False)

    @classmethod
    def over(cls, memory: bytearray) -> "Heap":
        """A heap around bytes that are already in use as one."""
        heap = cls.__new__(cls)
        heap.memory = memory
        return heap

    def malloc(self, n: int) -> int | None:
        if n <= 0:
            return None
        n = _round_up(n)
        for at, size, used in self._blocks():
            if not used and size >= n:
                self._take(at, size, n)
                return at + HEADER
        return None

    def free(self, address: int) -> None:
        at = self._find(address)
        size = self._size(at)
        before = None
        for other, other_size, used in self._blocks():
            if other >= at:
                break
            before = None if used else (other, other_size)
        after = at + HEADER + size
        if after < len(self.memory) and not self._used(after):
            size += HEADER + self._size(after)
        if before:
            at, size = before[0], before[1] + HEADER + size
        self._write(at, size, False)

    def realloc(self, address: int, n: int) -> int | None:
        at = self._find(address)
        if n <= 0:
            return None
        size, wanted = self._size(at), _round_up(n)
        after = at + HEADER + size
        room = size
        if after < len(self.memory) and not self._used(after):
            room += HEADER + self._size(after)
        if room >= wanted:
            self._take(at, room, wanted)
            return address
        new = self.malloc(n)
        if new is None:
            return None
        self.memory[new:new + size] = self.memory[address:address + size]
        self.free(address)
        return new

    def _write(self, at: int, size: int, used: bool) -> None:
        struct.pack_into("<II", self.memory, at, size, used)

    def _size(self, at: int) -> int:
        return struct.unpack_from("<I", self.memory, at)[0]

    def _used(self, at: int) -> bool:
        return bool(struct.unpack_from("<I", self.memory, at + 4)[0])

    def _blocks(self):
        at = 0
        while at < len(self.memory):
            size = self._size(at)
            yield at, size, self._used(at)
            at += HEADER + size

    def _take(self, at: int, size: int, wanted: int) -> None:
        """Use the first `wanted` bytes of a block of `size`; what is left becomes a free block."""
        rest = size - wanted
        if rest >= HEADER + 8:
            self._write(at + HEADER + wanted, rest - HEADER, False)
            size = wanted
            self._join_after(at + HEADER + wanted)
        self._write(at, size, True)

    def _join_after(self, at: int) -> None:
        after = at + HEADER + self._size(at)
        if after < len(self.memory) and not self._used(after):
            self._write(at, self._size(at) + HEADER + self._size(after), False)

    def _find(self, address: int) -> int:
        for at, _, used in self._blocks():
            if at + HEADER == address and used:
                return at
        raise ValueError(f"{address} is not in use")


def _round_up(n: int) -> int:
    return (n + 7) // 8 * 8
