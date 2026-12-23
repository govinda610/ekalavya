from collections import Counter


class FakeFile:
    def __init__(self, disk, path):
        self._disk, self._path, self._at = disk, path, 0
        disk.open_now += 1

    def read(self, n: int = -1) -> bytes:
        data = self._disk.files[self._path]
        if self._path in self._disk.broken:
            raise OSError("bad sector")
        end = len(data) if n < 0 else min(len(data), self._at + n)
        part = data[self._at:end]
        for offset in (self._at, end - 1):
            if part:
                self._disk.byte_reads[(self._path, offset)] += 1
        self._at = end
        self._disk.bytes_read[self._path] += len(part)
        self._disk.biggest_read = max(self._disk.biggest_read, len(part))
        return part

    def seek(self, position: int) -> None:
        self._at = position

    def close(self) -> None:
        self._disk.open_now -= 1


class FakeDisk:
    def __init__(self, files: dict[str, bytes], broken=()):
        self.files, self.broken = files, set(broken)
        self.bytes_read: Counter = Counter()
        self.byte_reads: Counter = Counter()   # how often a given byte was read
        self.biggest_read = 0
        self.open_now = 0

    def paths(self) -> list[str]:
        return list(self.files)

    def size(self, path: str) -> int:
        return len(self.files[path])

    def open(self, path: str) -> FakeFile:
        return FakeFile(self, path)
