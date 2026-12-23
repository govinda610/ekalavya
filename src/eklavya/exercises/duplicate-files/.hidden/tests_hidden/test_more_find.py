import random

from dedupe.find import find_duplicates
from fakes.disk import FakeDisk


def test_empty_files():
    disk = FakeDisk({"b": b"", "a": b"", "c": b"x"})
    assert find_duplicates(disk) == [["a", "b"]]


def test_exactly_at_the_first_part():
    for n in (1023, 1024, 1025):
        disk = FakeDisk({"a": b"q" * n, "b": b"q" * n, "c": b"q" * (n - 1) + b"r"})
        assert find_duplicates(disk) == [["a", "b"]], n
        assert disk.bytes_read["a"] == n


def test_random_files():
    rng = random.Random(2)
    files = {f"f{i}": bytes([rng.choice(b"ab")]) * rng.choice([0, 3, 3000]) for i in range(40)}
    groups = {}
    for path, content in files.items():
        groups.setdefault(content, []).append(path)
    assert find_duplicates(FakeDisk(files)) == sorted(sorted(g) for g in groups.values() if len(g) > 1)


def test_only_one_readable_copy_is_not_a_group():
    assert find_duplicates(FakeDisk({"a": b"s", "b": b"s"}, broken=["a"])) == []


def test_files_are_closed():
    disk = FakeDisk({"a": b"x" * 3000, "b": b"x" * 3000})
    find_duplicates(disk)
    assert disk.open_now == 0
