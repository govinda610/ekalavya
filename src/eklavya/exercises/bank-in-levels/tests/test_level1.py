from bank.bank import Bank


def test_create_deposit_transfer():
    b = Bank()
    assert b.create(1, "a") and b.create(2, "b") and not b.create(3, "a")
    assert b.deposit(4, "a", 100) == 100
    assert b.transfer(5, "a", "b", 30) == 70
    assert b.deposit(6, "b", 1) == 31


def test_refusals():
    b = Bank()
    b.create(1, "a"); b.create(1, "b"); b.deposit(1, "a", 10)
    assert b.deposit(2, "x", 5) is None and b.transfer(2, "a", "x", 5) is None
    assert b.transfer(2, "a", "a", 5) is None and b.transfer(2, "a", "b", 11) is None
    assert b.transfer(3, "a", "b", 10) == 0
