from memdb.database import Database


def test_scan_is_sorted():
    db = Database()
    for field, value in (("c", "3"), ("a", "1"), ("b", "2")):
        db.set("k", field, value)
    assert db.scan("k") == "a(1), b(2), c(3)"


def test_scan_by_prefix_and_nothing():
    db = Database()
    db.set("k", "city", "Rome"); db.set("k", "citizen", "yes"); db.set("k", "age", "9")
    assert db.scan("k", "cit") == "citizen(yes), city(Rome)"
    assert db.scan("k", "z") == "" and db.scan("nobody") == ""
