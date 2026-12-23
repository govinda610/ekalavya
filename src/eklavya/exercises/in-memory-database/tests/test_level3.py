from memdb.database import Database


def test_a_value_expires_at_exactly_now_plus_ttl():
    db = Database()
    db.set_at("k", "f", "v", 10, ttl=5)
    assert db.get_at("k", "f", 14) == "v"
    assert db.get_at("k", "f", 15) is None


def test_setting_again_replaces_the_ttl():
    db = Database()
    db.set_at("k", "f", "v", 1, ttl=5)
    db.set_at("k", "f", "w", 2)
    assert db.get_at("k", "f", 100) == "w"


def test_an_expired_value_cannot_be_deleted_or_scanned():
    db = Database()
    db.set_at("k", "a", "1", 1, ttl=2)
    db.set_at("k", "b", "2", 1)
    assert db.scan_at("k", 2) == "a(1), b(2)" and db.scan_at("k", 3) == "b(2)"
    assert db.delete_at("k", "a", 3) is False


def test_untimed_values_live_on():
    db = Database()
    db.set("k", "f", "v")
    assert db.get_at("k", "f", 1000) == "v"
