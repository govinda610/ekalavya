import pytest

from dedupe.find import CHUNK, find_duplicates
from fakes.disk import FakeDisk


def test_groups_are_found_and_sorted():
    disk = FakeDisk({"z": b"one", "b": b"two", "a": b"one", "c": b"two", "d": b"six"})
    assert find_duplicates(disk) == [["a", "z"], ["b", "c"]]


def test_a_size_nobody_shares_is_never_read():
    disk = FakeDisk({"a": b"x" * 10, "b": b"x" * 11, "c": b"y" * 10})
    assert find_duplicates(disk) == [] and disk.bytes_read["b"] == 0


@pytest.mark.concept("Big-O notation and complexity analysis")
def test_a_different_start_is_noticed_early():
    disk = FakeDisk({"a": b"a" * 500_000, "b": b"b" * 500_000})
    assert find_duplicates(disk) == []
    assert max(disk.bytes_read.values()) <= 1024, f"read {max(disk.bytes_read.values())} bytes of one file"


def test_same_start_different_end():
    start = b"h" * 5000
    disk = FakeDisk({"a": start + b"1", "b": start + b"2", "c": start + b"1"})
    assert find_duplicates(disk) == [["a", "c"]]


def test_nothing_is_read_twice_or_all_at_once():
    big = b"0123456789" * 30_000
    disk = FakeDisk({"a": big, "b": big})
    assert find_duplicates(disk) == [["a", "b"]]
    assert disk.bytes_read["a"] == len(big), "part of the file was read again"
    assert disk.biggest_read <= CHUNK


def test_an_unreadable_file_is_left_out():
    disk = FakeDisk({"a": b"same", "b": b"same", "c": b"same"}, broken=["b"])
    assert find_duplicates(disk) == [["a", "c"]] and disk.open_now == 0
