from memdb.database import Database


def test_empty_text_is_a_value():
    db = Database()
    db.set("k", "f", "")
    assert db.get("k", "f") == "" and db.scan("k") == "f()" and db.delete("k", "f") is True


def test_a_key_that_is_part_of_another_key():
    db = Database()
    db.set("k", "f", "1"); db.set("kk", "f", "2")
    assert db.scan("k") == "f(1)" and db.scan("kk") == "f(2)"


def test_two_writes_at_the_same_time_the_last_one_counts():
    db = Database()
    db.set_at("k", "f", "a", 3); db.set_at("k", "f", "b", 3)
    assert db.get_at("k", "f", 3) == "b" and db.get_when("k", "f", 9, 3) == "b"


def test_rollback_to_before_a_delete_and_twice():
    db = Database()
    db.set_at("k", "f", "v", 1, ttl=100)     # until 101
    db.delete_at("k", "f", 5)
    db.rollback(10, 4)                       # 97 left
    assert db.get_at("k", "f", 106) == "v" and db.get_at("k", "f", 107) is None
    db.rollback(20, 6)                       # at 6 it was deleted
    assert db.get_at("k", "f", 20) is None


def test_expired_at_the_rollback_point_stays_gone():
    db = Database()
    db.set_at("k", "f", "v", 1, ttl=2)
    db.rollback(10, 5)
    assert db.get_at("k", "f", 10) is None


def test_a_new_value_after_a_rollback():
    db = Database()
    db.set_at("k", "f", "a", 1)
    db.rollback(5, 0)
    db.set_at("k", "f", "b", 6, ttl=1)
    assert [db.get_at("k", "f", t) for t in (5, 6, 7)] == [None, "b", None]
