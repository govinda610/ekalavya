import pytest

from editor.buffer import Buffer


@pytest.mark.concept("DS&A: linked lists, stacks, queues")
def test_back_and_forward():
    b = Buffer("a")
    b.insert(1, "bcd"); b.delete(0, 2)
    assert b.text() == "cd"
    assert b.undo() and b.text() == "abcd" and b.undo() and b.text() == "a" and not b.undo()
    assert b.redo() and b.redo() and b.text() == "cd" and not b.redo()


def test_a_new_edit_forgets_what_was_undone():
    b = Buffer()
    b.insert(0, "one"); b.undo(); b.insert(0, "two")
    assert not b.redo() and b.text() == "two"


def test_typing_is_one_step():
    b = Buffer()
    for i, c in enumerate("word"):
        b.insert(i, c)
    b.insert(4, "\n"); b.insert(5, "x")
    b.undo(); assert b.text() == "word\n"
    b.undo(); assert b.text() == "word"
    b.undo(); assert b.text() == ""


def test_what_breaks_up_typing():
    b = Buffer()
    b.insert(0, "a"); b.insert(0, "b")
    b.undo(); assert b.text() == "a"
    b.insert(1, "c"); b.undo(); assert b.text() == "a", "typing after an undo starts a new step"


def test_nothing_is_not_an_edit():
    b = Buffer("a")
    b.insert(0, ""); b.delete(1, 5); b.delete(0, 0)
    assert not b.undo()
