import pytest

from memdb.database import Database


@pytest.mark.concept("OOP: classes, instances, methods (instance/class/static)")
def test_asking_about_the_past():
    db = Database()
    db.set_at("k", "f", "one", 1)
    db.set_at("k", "f", "two", 5)
    db.delete_at("k", "f", 9)
    assert [db.get_when("k", "f", 10, at) for at in (0, 1, 4, 5, 8, 9)] == [None, "one", "one", "two", "two", None]


def test_rollback_brings_back_values_with_the_time_they_had_left():
    db = Database()
    db.set_at("k", "f", "v", 10, ttl=10)     # until 20
    db.set_at("k", "g", "late", 16)
    db.rollback(100, 15)                     # f had 5 left at time 15
    assert db.get_at("k", "f", 104) == "v"
    assert db.get_at("k", "f", 105) is None
    assert db.get_at("k", "g", 101) is None


def test_the_past_before_a_rollback_can_still_be_asked():
    db = Database()
    db.set_at("k", "f", "old", 1)
    db.set_at("k", "f", "new", 5)
    db.rollback(10, 2)
    assert db.get_at("k", "f", 10) == "old" and db.get_when("k", "f", 11, 6) == "new"
