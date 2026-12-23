import hashlib

CHUNK = 64 * 1024
FIRST = 1024


def find_duplicates(disk) -> list[list[str]]:
    """Groups of paths with the same content.

    `disk.paths()` lists the files, `disk.size(path)` gives a size without reading, and
    `disk.open(path)` returns an object with `read(n)`, `seek(position)` and `close()`."""
    groups = _split(disk.paths(), disk.size)
    found = []
    for same_size in groups:
        for same_start in _split(same_size, lambda p: _read_hash(disk, p, 0, FIRST)):
            if disk.size(same_start[0]) <= FIRST:
                found.append(same_start)
            else:
                # the first part is known to be equal, so only the rest is read
                found += _split(same_start, lambda p: _read_hash(disk, p, FIRST, None))
    return sorted(sorted(group) for group in found)


def _split(paths, key) -> list[list[str]]:
    """Paths grouped by key(path), without groups of one and without unreadable files."""
    groups: dict = {}
    for path in paths:
        try:
            groups.setdefault(key(path), []).append(path)
        except OSError:
            continue
    return [group for group in groups.values() if len(group) > 1]


def _read_hash(disk, path: str, start: int, length: int | None) -> str:
    digest = hashlib.sha256()
    file = disk.open(path)
    try:
        if start:
            file.seek(start)
        while length is None or length > 0:
            data = file.read(CHUNK if length is None else length)
            if not data:
                break
            digest.update(data)
            if length is not None:
                length -= len(data)
    finally:
        file.close()
    return digest.hexdigest()
