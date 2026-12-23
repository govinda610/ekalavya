import random

from editor.buffer import Buffer


def test_random_edits_against_a_list_of_versions():
    rng = random.Random(9)
    for _ in range(40):
        b, versions, now = Buffer("start"), ["start"], 0
        for _ in range(60):
            text, action = b.text(), rng.random()
            if action < 0.35:
                b.insert(rng.randrange(len(text) + 1), rng.choice(["xy", "\n\n", "long one"]))
            elif action < 0.55:
                b.delete(rng.randrange(len(text) + 1), rng.randrange(4))
            elif action < 0.7 and len(text) > 6:
                b.edit_all(rng.sample(range(0, len(text) + 1, 3), 2), rng.choice(["", "Q", "QRS"]), delete=rng.randrange(4))
            elif action < 0.85:
                assert b.undo() == (now > 0)
                now = max(0, now - 1)
                assert b.text() == versions[now]
                continue
            else:
                assert b.redo() == (now < len(versions) - 1)
                now = min(len(versions) - 1, now + 1)
                assert b.text() == versions[now]
                continue
            if b.text() != text:
                versions[now + 1:] = [b.text()]
                now += 1


def test_typing_after_a_delete_or_elsewhere_is_a_new_step():
    b = Buffer()
    b.insert(0, "a"); b.insert(1, "b"); b.delete(1, 1); b.insert(1, "c")
    b.undo(); assert b.text() == "a"
    b.undo(); assert b.text() == "ab"
    b.undo(); assert b.text() == ""


def test_a_pasted_text_is_its_own_step():
    b = Buffer()
    b.insert(0, "a"); b.insert(1, "PASTE"); b.insert(6, "z")
    b.undo(); assert b.text() == "aPASTE"
    b.undo(); assert b.text() == "a"


def test_places_go_both_ways():
    b = Buffer("a\n\nbcd\n")
    assert all(b.at(*b.where(i)) == i for i in range(8))
