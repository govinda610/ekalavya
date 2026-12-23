from bank.bank import Bank


def make():
    b = Bank()
    b.create(1, "a"); b.create(1, "b"); b.deposit(1, "a", 100)
    return b


def test_a_due_payment_happens_before_the_next_call():
    b = make()
    assert b.schedule(2, "a", 60, 10) == "payment1"
    assert b.deposit(11, "a", 1) == 101
    assert b.transfer(12, "a", "b", 50) is None, "the payment due at 12 comes first and leaves 41"
    assert b.top_spenders(13, 1) == ["a(60)"]


def test_no_money_no_payment():
    b = make()
    b.schedule(2, "a", 80, 5); b.schedule(2, "a", 30, 5); b.schedule(3, "a", 20, 4)
    assert b.deposit(9, "a", 1) == 1, "80 and 20 are paid, 30 is skipped"


def test_cancel():
    b = make()
    name = b.schedule(2, "a", 10, 5)
    assert not b.cancel(3, "b", name) and b.cancel(3, "a", name) and not b.cancel(3, "a", name)
    late = b.schedule(4, "a", 10, 2)
    assert late == "payment2" and not b.cancel(6, "a", late), "it was paid at 6 before the cancel"
    assert b.schedule(7, "nobody", 1, 1) is None
