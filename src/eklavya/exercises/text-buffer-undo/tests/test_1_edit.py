import pytest

from editor.buffer import Buffer


def test_insert_and_delete():
    b = Buffer("hello")
    b.insert(5, " world"); b.insert(0, ">")
    assert b.text() == ">hello world"
    assert b.delete(0, 1) == ">" and b.delete(5, 99) == " world" and b.text() == "hello"
    with pytest.raises(IndexError):
        b.insert(6, "x")


def test_lines_and_places():
    b = Buffer("ab\n\ncde")
    assert [b.line(i) for i in range(3)] == ["ab", "", "cde"]
    assert [b.where(i) for i in (0, 2, 3, 4, 7)] == [(0, 0), (0, 2), (1, 0), (2, 0), (2, 3)]
    assert b.at(2, 1) == 5 and b.at(0, 99) == 2 and b.at(1, 3) == 3
    for bad in (lambda: b.line(3), lambda: b.where(8), lambda: b.at(9, 0)):
        with pytest.raises(IndexError):
            bad()
