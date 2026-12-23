import hashlib

CHUNK = 64 * 1024
FIRST = 1024


def find_duplicates(disk) -> list[list[str]]:
    """Groups of paths with the same content.

    `disk.paths()` lists the files, `disk.size(path)` gives a size without reading, and
    `disk.open(path)` returns an object with `read(n)`, `seek(position)` and `close()`."""
    raise NotImplementedError
