import pytest

from bank.bank import Bank


@pytest.mark.concept("OOP: classes, instances, methods (instance/class/static)")
def test_past_balances():
    b = Bank()
    b.create(5, "a"); b.deposit(6, "a", 10); b.deposit(8, "a", 5); b.schedule(8, "a", 3, 2)
    assert [b.balance_at(20, "a", t) for t in (4, 5, 6, 7, 8, 9, 10)] == [None, 0, 10, 10, 15, 15, 12]


def test_merging_moves_everything():
    b = Bank()
    for name in ("a", "b", "c"):
        b.create(1, name); b.deposit(1, name, 50)
    b.transfer(2, "b", "c", 20)
    waiting = b.schedule(3, "b", 10, 100)
    assert b.merge(4, "a", "b") and not b.merge(4, "a", "b") and not b.merge(4, "a", "a")
    assert b.deposit(5, "a", 1) == 81 and b.deposit(5, "b", 1) is None
    assert b.top_spenders(6, 9) == ["a(20)", "c(0)"]
    assert b.cancel(7, "a", waiting)
    assert b.balance_at(8, "a", 3) == 50 and b.balance_at(8, "a", 4) == 80 and b.balance_at(8, "b", 3) is None
