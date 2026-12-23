import pytest

from editor.buffer import Buffer


def test_the_same_edit_everywhere():
    b = Buffer("one\ntwo\nsix")
    assert b.edit_all([0, 4, 8], "- ") == [2, 8, 14]
    assert b.text() == "- one\n- two\n- six"
    b.undo(); assert b.text() == "one\ntwo\nsix"
    b.redo(); assert b.text() == "- one\n- two\n- six"


def test_replace_in_any_order():
    b = Buffer("foo(foo, foo)")
    assert b.edit_all([9, 0, 4], "x", delete=3) == [6, 1, 3]
    assert b.text() == "x(x, x)"
    b.undo(); assert b.text() == "foo(foo, foo)"


def test_edits_that_touch():
    b = Buffer("abcdef")
    for cursors, delete in (([1, 2], 2), ([3, 3], 0)):
        with pytest.raises(ValueError):
            b.edit_all(cursors, "x", delete=delete)
    assert b.text() == "abcdef" and not b.undo()
    b.edit_all([0, 2], "", delete=2)
    assert b.text() == "ef"
