from memdb.database import Database


def test_set_get_and_replace():
    db = Database()
    db.set("ada", "city", "London")
    db.set("ada", "city", "Paris")
    assert db.get("ada", "city") == "Paris"


def test_missing_things_are_none():
    db = Database()
    db.set("ada", "city", "London")
    assert db.get("ada", "age") is None and db.get("bob", "city") is None


def test_delete_says_whether_it_was_there():
    db = Database()
    db.set("ada", "city", "London")
    assert db.delete("ada", "city") is True
    assert db.delete("ada", "city") is False
    assert db.get("ada", "city") is None
