from credits.ledger import CreditLedger


def test_a_grant_can_be_used_between_start_and_end():
    c = CreditLedger()
    c.grant("g", 100, start=10, end=20)
    assert [c.balance(t) for t in (9, 10, 19, 20)] == [0, 100, 100, 0]


def test_the_grant_that_expires_first_pays_first():
    c = CreditLedger()
    c.grant("long", 100, 0, 100)
    c.grant("short", 30, 0, 50)
    c.charge(40, 10)
    assert c.remaining(10) == {"long": 90} and c.balance(9) == 130


def test_late_news_changes_the_past():
    c = CreditLedger()
    c.grant("a", 50, 0, 100)
    c.charge(30, 40)
    assert c.balance(40) == 20
    c.grant("b", 25, 10, 60)          # it was there all along
    c.charge(5, 20)
    assert c.remaining(40) == {"a": 40} and c.balance(20) == 70


def test_credits_that_start_later_do_not_pay_old_debts():
    c = CreditLedger()
    c.grant("a", 10, 0, 100)
    c.charge(25, 5)
    c.grant("b", 100, 6, 100)
    assert c.owed(5) == 15 and c.owed(50) == 15 and c.balance(50) == 100


def test_asking_changes_nothing():
    c = CreditLedger()
    c.grant("a", 10, 0, 100); c.charge(4, 5)
    assert [c.balance(50) for _ in range(3)] == [6, 6, 6]
